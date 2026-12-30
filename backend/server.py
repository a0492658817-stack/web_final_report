"""Room Booking prototype. Run from anywhere with python backend/server.py."""
import json
import hmac
import secrets
import threading
import time
from http.cookies import SimpleCookie
import os
import re
import sqlite3
import uuid
from datetime import date, datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("ROOM_BOOKING_DB", ROOT / "backend" / "room_booking.sqlite3"))
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
SECURE_COOKIE = os.environ.get("SECURE_COOKIE", "1" if os.getenv("RENDER") else "0") == "1"
SESSION_TTL = 8 * 3600
SESSIONS = {}
LOGIN_ATTEMPTS = {}
SESSION_LOCK = threading.Lock()
ROOMS = [
    ("R101", "Study Room 101", 4, "Available", "", "A quiet room for small study groups."),
    ("R102", "Study Room 102", 6, "Available", "", "A spacious room for group discussions."),
    ("R201", "Study Room 201", 8, "Available", "", "Large table and plenty of seats."),
    ("R202", "Study Room 202", 4, "Closed", "Air conditioner maintenance.", "Temporarily unavailable."),
]

def connect():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db

def initialize():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS rooms (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, capacity INTEGER NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('Available','Closed')),
            reason TEXT NOT NULL, description TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS bookings (
            bookingNumber TEXT PRIMARY KEY, roomId TEXT NOT NULL REFERENCES rooms(id),
            date TEXT NOT NULL, startTime TEXT NOT NULL, endTime TEXT NOT NULL,
            people INTEGER NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('Pending','Confirmed','Cancelled')),
            createdAt TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS booking_slot ON bookings(roomId,date,status);
        """)
        db.executemany("INSERT OR IGNORE INTO rooms VALUES (?,?,?,?,?,?)", ROOMS)

class APIError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message

def fail(status, message):
    raise APIError(status, message)

def valid_slot(p):
    try:
        day = p["date"]
        if date.fromisoformat(day).isoformat() != day or day < date.today().isoformat():
            raise ValueError()
        start, end = p["startTime"], p["endTime"]
        if not all(re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", t) for t in (start,end)) or start >= end:
            raise ValueError()
        people = p["people"]
        if type(people) is not int or not 1 <= people <= 20:
            raise ValueError()
        return day, start, end, people
    except (KeyError, ValueError, TypeError):
        fail(400, "Enter a valid date, time interval and group size.")

def conflict(db, room, day, start, end):
    return db.execute("""SELECT 1 FROM bookings WHERE roomId=? AND date=?
        AND status IN ('Pending','Confirmed') AND startTime < ? AND endTime > ? LIMIT 1""",
        (room, day, end, start)).fetchone() is not None

def rows(cursor):
    return [dict(row) for row in cursor]

class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        super().end_headers()

    def log_request(self, code="-", size="-"):
        # No student emails or booking identifiers in URL query logs.
        self.log_message('%s %s %s %s', self.command, urlsplit(self.path).path.split("?",1)[0], code, size)

    def token(self):
        try:
            jar = SimpleCookie(self.headers.get("Cookie", ""))
            return jar["room_admin"].value if "room_admin" in jar else ""
        except Exception:
            return ""

    def is_admin(self):
        token = self.token()
        with SESSION_LOCK:
            until = SESSIONS.get(token, 0)
            if until > time.monotonic():
                return True
            SESSIONS.pop(token, None)
        return False

    def require_admin(self):
        if not self.is_admin():
            fail(401, "Staff sign-in required.")

    def check_origin(self):
        origin = self.headers.get("Origin")
        if origin and (urlsplit(origin).scheme not in ("http", "https") or
                       urlsplit(origin).netloc.lower() != self.headers.get("Host", "").lower()):
            fail(403, "Cross-origin changes are not allowed.")

    def session_cookie(self, token, age):
        return f"room_admin={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}" + ("; Secure" if SECURE_COOKIE else "")

    def login(self, p):
        if not ADMIN_PASSWORD:
            fail(503, "Staff authentication has not been configured.")
        key = self.client_address[0]
        now = time.monotonic()
        with SESSION_LOCK:
            for k, times in list(LOGIN_ATTEMPTS.items()):
                kept = [t for t in times if now-t < 60]
                if kept: LOGIN_ATTEMPTS[k] = kept
                else: LOGIN_ATTEMPTS.pop(k, None)
            attempts = LOGIN_ATTEMPTS.setdefault(key, [])
            if len(attempts) >= 10:
                fail(429, "Too many sign-in attempts. Try again in a minute.")
            user, password = p.get("username"), p.get("password")
            valid = isinstance(user, str) and isinstance(password, str) and hmac.compare_digest(user.encode(), ADMIN_USER.encode()) and hmac.compare_digest(password.encode(), ADMIN_PASSWORD.encode())
            if not valid:
                attempts.append(now)
                fail(401, "Invalid username or password.")
            LOGIN_ATTEMPTS.pop(key, None)
            for t, expires in list(SESSIONS.items()):
                if expires <= now: SESSIONS.pop(t, None)
            SESSIONS.pop(self.token(), None)
            token = secrets.token_urlsafe(32)
            SESSIONS[token] = now + SESSION_TTL
        self.send_json(200, {"authenticated": True}, self.session_cookie(token, SESSION_TTL))

    def send_json(self, status, obj, cookie=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        if cookie: self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def payload(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16384:
                fail(400, "Invalid request size.")
            if self.headers.get_content_type() != "application/json":
                fail(415, "Expected application/json.")
            result = json.loads(self.rfile.read(length))
            if not isinstance(result, dict):
                raise ValueError()
            return result
        except (ValueError, UnicodeError):
            fail(400, "Invalid JSON.")

    def admin_page_allowed(self, path):
        normalized = Path(self.translate_path(path))
        admin = ROOT / "admin"
        if not normalized.is_relative_to(admin):
            return True
        relative = normalized.relative_to(admin).as_posix()
        return relative == "login.html" or relative.startswith(("css/", "js/")) or self.is_admin()

    def redirect(self, target):
        self.send_response(302)
        self.send_header("Location", target)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def do_GET(self):
        path = urlsplit(self.path).path
        if not self.admin_page_allowed(path):
            self.redirect("/admin/login.html")
            return
        if path.startswith("/api/"):
            self.dispatch("GET")
        elif path == "/":
            self.send_response(302)
            self.send_header("Location", "/user/")
            self.end_headers()
        elif path.startswith(("/user/", "/admin/", "/shared/")) and ".." not in path:
            super().do_GET()
        else:
            self.send_error(404)

    def do_HEAD(self):
        # Do not expose the database or source through static HEAD requests.
        path = urlsplit(self.path).path
        if not self.admin_page_allowed(path):
            self.redirect("/admin/login.html")
            return
        if path.startswith(("/user/", "/admin/", "/shared/")) and ".." not in path:
            super().do_HEAD()
        else:
            self.send_error(404)

    def translate_path(self, path):
        candidate = Path(super().translate_path(path)).resolve()
        if not any(candidate.is_relative_to(ROOT / folder) for folder in ("admin","user","shared")):
            return str(ROOT / "__not_public__")
        return str(candidate)

    def do_POST(self):
        self.dispatch("POST")

    def do_PATCH(self):
        self.dispatch("PATCH")

    def dispatch(self, method):
        try:
            path = urlsplit(self.path).path
            q = {k:v[0] for k,v in parse_qs(urlsplit(self.path).query).items()}
            if method in ("POST","PATCH"):
                self.check_origin()
            p = self.payload() if method in ("POST","PATCH") else {}
            if path == "/api/admin/login" and method == "POST":
                self.login(p)
                return
            if path == "/api/admin/logout" and method == "POST":
                with SESSION_LOCK:
                    SESSIONS.pop(self.token(), None)
                self.send_json(200, {"authenticated": False}, self.session_cookie("", 0))
                return
            if path.startswith("/api/admin/"):
                self.require_admin()
            with connect() as db:
                if method != "GET":
                    db.execute("BEGIN IMMEDIATE")
                status, output = self.route(db, method, path, q, p)
            self.send_json(status, output)
        except APIError as e:
            self.send_json(e.status, {"error":e.message})
        except sqlite3.Error:
            self.send_json(500, {"error":"Database unavailable. Please try again."})

    def route(self, db, method, path, q, p):
        if method == "GET" and path == "/api/health":
            db.execute("SELECT 1")
            return 200, {"status": "ok"}
        if method == "GET" and path == "/api/admin/session":
            return 200, {"authenticated": True}
        if method == "GET" and path == "/api/rooms":
            rooms = rows(db.execute("SELECT * FROM rooms ORDER BY id"))
            if q:
                try:
                    slot = valid_slot({**q, "people":int(q.get("people",0))})
                except ValueError:
                    fail(400,"Invalid group size.")
                day,start,end,people = slot
                rooms = [r for r in rooms if r["capacity"] >= people]
                for r in rooms:
                    if r["status"] != "Closed" and conflict(db,r["id"],day,start,end):
                        r["status"] = "Booked"
            return 200, rooms
        if method == "POST" and path == "/api/bookings":
            day,start,end,people = valid_slot(p)
            name,email = p.get("name"),p.get("email")
            if not isinstance(name,str) or not 1 <= len(name.strip()) <= 100 or not isinstance(email,str) or len(email)>150 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email.strip()):
                fail(400,"Enter a valid name and email.")
            room_id = p.get("roomId")
            if not isinstance(room_id,str):
                fail(400,"Invalid room.")
            room = db.execute("SELECT * FROM rooms WHERE id=?",(room_id,)).fetchone()
            if not room:
                fail(404,"Room not found.")
            if room["status"] == "Closed":
                fail(409,"This room is closed: "+room["reason"])
            if people > room["capacity"]:
                fail(400,"The room is too small for your group.")
            if conflict(db,room_id,day,start,end):
                fail(409,"This room has already been requested for this time.")
            number = "RB"+uuid.uuid4().hex[:12].upper()
            booking = (number,room_id,day,start,end,people,name.strip(),email.strip().lower(),"Pending",datetime.now(timezone.utc).isoformat())
            db.execute("INSERT INTO bookings VALUES (?,?,?,?,?,?,?,?,?,?)",booking)
            return 201, dict(db.execute("SELECT * FROM bookings WHERE bookingNumber=?",(number,)).fetchone())
        if method == "GET" and path == "/api/booking-status":
            item = db.execute("SELECT * FROM bookings WHERE lower(bookingNumber)=? AND lower(email)=?",
                (q.get("booking","").strip().lower(),q.get("email","").strip().lower())).fetchone()
            if not item:
                fail(404,"Booking not found. Please check your information.")
            return 200, dict(item)
        if method == "GET" and path == "/api/admin/bookings":
            sql = "SELECT * FROM bookings WHERE 1=1"
            args = []
            for key,col in (("date","date"),("room","roomId"),("status","status")):
                if q.get(key):
                    sql += " AND "+col+"=?"
                    args.append(q[key])
            return 200, rows(db.execute(sql+" ORDER BY createdAt DESC",args))
        if method == "PATCH" and path.startswith("/api/admin/bookings/"):
            number = path.rsplit("/",1)[-1]
            item = db.execute("SELECT * FROM bookings WHERE bookingNumber=?",(number,)).fetchone()
            if not item:
                fail(404,"Booking not found.")
            target = p.get("status")
            transitions = {"Pending":["Confirmed","Cancelled"],"Confirmed":["Cancelled"],"Cancelled":[]}
            if target not in transitions[item["status"]]:
                fail(409,"This status change is not allowed.")
            if target == "Confirmed":
                room = db.execute("SELECT status FROM rooms WHERE id=?",(item["roomId"],)).fetchone()
                if room["status"] == "Closed":
                    fail(409,"Room is closed. Reopen it before confirming or cancel the request.")
            db.execute("UPDATE bookings SET status=? WHERE bookingNumber=?",(target,number))
            return 200, {"status":target}
        if method == "PATCH" and path.startswith("/api/admin/rooms/"):
            room = path.rsplit("/",1)[-1]
            if not db.execute("SELECT 1 FROM rooms WHERE id=?",(room,)).fetchone():
                fail(404,"Room not found.")
            target,reason = p.get("status"),p.get("reason","")
            if target not in ("Closed","Available"):
                fail(400,"Invalid room status.")
            if target == "Closed" and (not isinstance(reason,str) or not 1 <= len(reason.strip()) <= 300):
                fail(400,"Enter a closure reason (1–300 characters).")
            db.execute("UPDATE rooms SET status=?, reason=? WHERE id=?",
                (target,reason.strip() if target=="Closed" else "",room))
            return 200, {"status":target}
        fail(404,"Endpoint not found.")

if __name__ == "__main__":
    if len(ADMIN_PASSWORD) < 12:
        raise SystemExit("Set ADMIN_PASSWORD to a private password of at least 12 characters before starting.")
    initialize()
    host = os.getenv("HOST", "0.0.0.0" if os.getenv("RENDER") else "127.0.0.1")
    port = int(os.getenv("PORT","8000"))
    with ThreadingHTTPServer((host,port),partial(Handler,directory=str(ROOT))) as server:
        print(f"Room Booking: http://{host}:{port}/user/ | Admin: /admin/",flush=True)
        server.serve_forever()
