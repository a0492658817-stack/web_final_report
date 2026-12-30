import json
import tempfile
import threading
import unittest
from datetime import date, timedelta
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen, build_opener, HTTPCookieProcessor
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.parse import urlencode
import server

class BookingFlow(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        server.DB=Path(self.tmp.name)/"test.sqlite3"
        server.ADMIN_USER = "test-staff"
        server.ADMIN_PASSWORD = "test-only-synthetic-password"
        server.SECURE_COOKIE = False
        with server.SESSION_LOCK:
            server.SESSIONS.clear()
            server.LOGIN_ATTEMPTS.clear()
        server.initialize()
        self.httpd=ThreadingHTTPServer(("127.0.0.1",0),partial(server.Handler,directory=str(server.ROOT)))
        self.thread=threading.Thread(target=self.httpd.serve_forever,daemon=True)
        self.thread.start()
        self.base=f"http://127.0.0.1:{self.httpd.server_port}"
        self.client = build_opener(HTTPCookieProcessor(CookieJar()))
        self.assertEqual(self.req("admin/login","POST",{"username":server.ADMIN_USER,"password":server.ADMIN_PASSWORD})[0],200)
        self.booking={"roomId":"R101","date":(date.today()+timedelta(days=1)).isoformat(),
                      "startTime":"14:00","endTime":"16:00","people":4,"name":"Demo Student","email":"demo@example.com"}
    def tearDown(self):
        self.httpd.shutdown(); self.httpd.server_close(); self.thread.join(); self.tmp.cleanup()
    def req(self,path,method="GET",data=None,anonymous=False):
        req=Request(self.base+"/api/"+path,method=method,headers={"Content-Type":"application/json"},
                    data=None if data is None else json.dumps(data).encode())
        try:
            with (urlopen(req) if anonymous else self.client.open(req)) as res: return res.status,json.load(res)
        except HTTPError as e: return e.code,json.load(e)
    def test_complete_flow(self):
        code,b=self.req("bookings","POST",self.booking)
        self.assertEqual((code,b["status"]),(201,"Pending"))
        self.assertEqual(self.req("bookings","POST",self.booking)[0],409)
        filt=urlencode({"date":self.booking["date"],"room":"R101","status":"Pending"})
        self.assertEqual(len(self.req("admin/bookings?"+filt)[1]),1)
        path="admin/bookings/"+b["bookingNumber"]
        self.assertEqual(self.req(path,"PATCH",{"status":"Confirmed"})[0],200)
        lookup="booking-status?"+urlencode({"booking":b["bookingNumber"],"email":b["email"]})
        self.assertEqual(self.req(lookup)[1]["status"],"Confirmed")
        self.assertEqual(self.req(path,"PATCH",{"status":"Cancelled"})[0],200)
        self.assertEqual(self.req(lookup)[1]["status"],"Cancelled")
        self.assertEqual(self.req(path,"PATCH",{"status":"Confirmed"})[0],409)
        self.assertEqual(self.req("bookings","POST",self.booking)[0],201)
    def test_room_closure(self):
        self.assertEqual(self.req("admin/rooms/R101","PATCH",{"status":"Closed","reason":"Maintenance"})[0],200)
        room=self.req("rooms")[1][0]
        self.assertEqual((room["status"],room["reason"]),("Closed","Maintenance"))
        self.assertEqual(self.req("bookings","POST",self.booking)[0],409)
        self.assertEqual(self.req("admin/rooms/R101","PATCH",{"status":"Available"})[0],200)
        self.assertEqual(self.req("bookings","POST",self.booking)[0],201)
        self.assertEqual(self.req("admin/rooms/R102","PATCH",{"status":"Closed","reason":""})[0],400)
    def test_capacity_and_adjacent_slots(self):
        self.assertEqual(self.req("bookings","POST",{**self.booking,"people":5})[0],400)
        self.assertEqual(self.req("bookings","POST",self.booking)[0],201)
        self.assertEqual(self.req("bookings","POST",{**self.booking,"startTime":"16:00","endTime":"17:00"})[0],201)
        q=urlencode({key:self.booking[key] for key in ["date","startTime","endTime","people"]})
        self.assertEqual(self.req("rooms?"+q)[1][0]["status"],"Booked")
    def test_admin_authentication(self):
        self.assertEqual(self.req("admin/bookings",anonymous=True)[0],401)
        self.assertEqual(self.req("admin/rooms/R101","PATCH",{"status":"Closed","reason":"test"},anonymous=True)[0],401)
        self.assertEqual(self.req("admin/login","POST",{"username":"test-staff","password":"wrong"} ,anonymous=True)[0],401)
        self.assertEqual(self.req("admin/session")[0],200)
        self.assertEqual(self.req("admin/logout","POST",{})[0],200)
        self.assertEqual(self.req("admin/bookings")[0],401)
        self.assertEqual(self.req("rooms",anonymous=True)[0],200)
        self.assertEqual(self.req("health",anonymous=True)[0],200)
        with urlopen(self.base+"/admin/") as response:
            self.assertTrue(response.geturl().endswith("/admin/login.html"))
    def test_database_not_served(self):
        for route in ("/backend/room_booking.sqlite3", "/user/%2e%2e/backend/server.py"):
            with self.assertRaises(HTTPError) as error: urlopen(self.base+route)
            self.assertEqual(error.exception.code,404)
    def test_private_file_not_served(self):
        with self.assertRaises(HTTPError) as error: urlopen(self.base+"/backend/server.py")
        self.assertEqual(error.exception.code,404)

if __name__=="__main__":
    unittest.main()
