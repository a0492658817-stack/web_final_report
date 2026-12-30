const dateInput = document.getElementById("bookingDate");
const searchForm = document.getElementById("searchForm");
const roomList = document.getElementById("roomList");
const searchMessage = document.getElementById("searchMessage");

function renderRooms(rooms, date, start, end, people) {
    roomList.innerHTML = "";

    document.getElementById("resultCount").textContent =
        `${rooms.length} room(s)`;

    if (rooms.length === 0) {
        roomList.innerHTML =
            '<div class="empty-state">No rooms available. Try another time.</div>';
        return;
    }

    rooms.forEach(room => {
        const isClosed = room.status === "Closed";
        const isBooked = room.status === "Booked";

        const card = document.createElement("article");
        card.className = "room-card";

        if (isClosed) {
            card.classList.add("room-closed");
        }

        const top = document.createElement("div");
        top.className = "room-card-top";

        const roomId = document.createElement("span");
        roomId.className = "room-id";
        roomId.textContent = room.id;

        const status = document.createElement("span");
        status.className = isClosed
            ? "status status-closed"
            : isBooked ? "status status-pending" : "status status-available";
        status.textContent = room.status;

        top.append(roomId, status);

        const title = document.createElement("h3");
        title.textContent = room.name;

        const description = document.createElement("p");
        description.className = "room-description";
        description.textContent = room.description;

        const capacity = document.createElement("p");
        capacity.className = "capacity";
        capacity.textContent =
            `Capacity: ${room.capacity} people`;

        card.append(top, title, description, capacity);

        if (isClosed) {
            const reason = document.createElement("p");
            reason.className = "closure-reason";
            reason.textContent = room.reason;
            card.append(reason);
        } else if (!isBooked) {
            const link = document.createElement("a");
            link.className = "btn btn-primary room-action";

            link.href =
                `booking.html?room=${encodeURIComponent(room.id)}` +
                `&date=${encodeURIComponent(date)}` +
                `&start=${encodeURIComponent(start)}` +
                `&end=${encodeURIComponent(end)}` +
                `&people=${encodeURIComponent(people)}`;

            link.textContent = "Book this room";
            card.append(link);
        }

        roomList.append(card);
    });
}

async function searchRooms(date, start, end, people, overview=false) {
    const version = ++searchVersion;
    if (!date || !start || !end || start >= end || !Number.isInteger(people) || people < 1) {
        searchMessage.textContent = "Please enter valid search information.";
        searchMessage.className = "message error";
        roomList.replaceChildren();
        return;
    }
    searchMessage.textContent = "";
    searchMessage.className = "message";
    try {
        const query = new URLSearchParams({date,startTime:start,endTime:end,people:String(overview?1:people)});
        const rooms = await api("rooms?" + query);
        if (version !== searchVersion) return;
        renderRooms(rooms, date, start, end, people);
        if (overview) {
            // Overview includes every room; links use the actual default group size.
            [...roomList.querySelectorAll(".room-card")].forEach((card,i) => {
                if (rooms[i].capacity < people) card.querySelector(".room-action")?.remove();
            });
        }
    } catch(e) {
        if(version !== searchVersion) return;
        searchMessage.textContent = e.message;
        searchMessage.className = "message error";
        roomList.replaceChildren();
    }
}
function getToday() {
    const date = new Date();
    date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
    return date.toISOString().slice(0, 10);
}
let searchVersion=0, overview=true;
dateInput.min = getToday();
dateInput.value = getToday();
function updateRooms() {
    searchRooms(dateInput.value, document.getElementById("startTime").value,
        document.getElementById("endTime").value, Number(document.getElementById("people").value), overview);
}
searchForm.addEventListener("submit",event=>{event.preventDefault();overview=false;updateRooms();});
updateRooms();
window.addEventListener("focus",updateRooms);
setInterval(updateRooms,15000);
