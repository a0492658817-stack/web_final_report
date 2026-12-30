


const params = new URLSearchParams(window.location.search);

const bookingDetails = {
    roomId: params.get("room") || "",
    date: params.get("date") || "",
    startTime: params.get("start") || "",
    endTime: params.get("end") || "",
    people: Number(params.get("people") || 0)
};

const selectedRoom = document.getElementById("selectedRoom");
const bookingForm = document.getElementById("bookingForm");
const formMessage = document.getElementById("formMessage");

async function showSelectedRoom() {
    try {
    const rooms = await api("rooms");
    const room = rooms.find(r=>r.id===bookingDetails.roomId);
    if (
        !room || room.status === "Closed" || bookingDetails.people > room.capacity ||
        !bookingDetails.date ||
        !bookingDetails.startTime ||
        !bookingDetails.endTime ||
        bookingDetails.startTime >= bookingDetails.endTime ||
        !Number.isInteger(bookingDetails.people) || bookingDetails.people < 1
    ) {
        selectedRoom.textContent =
            "Invalid selection. Please return to Home.";

        bookingForm.hidden = true;
        return false;
    }

    selectedRoom.replaceChildren();

    const details = [
        room.name,
        `Date: ${bookingDetails.date}`,
        `Time: ${bookingDetails.startTime} - ${bookingDetails.endTime}`,
        `People: ${bookingDetails.people}`
    ];

    details.forEach((item, index) => {
        const p = document.createElement("p");

        if (index === 0) {
            const strong = document.createElement("strong");
            strong.textContent = item;
            p.append(strong);
        } else {
            p.textContent = item;
        }

        selectedRoom.append(p);
    });

    bookingForm.hidden = false;
    return true;
    } catch(e) { selectedRoom.textContent=e.message; bookingForm.hidden=true; return false; }
}

bookingForm.hidden=true;
showSelectedRoom();
bookingForm.addEventListener("submit",async event=>{
    event.preventDefault();
    const button=bookingForm.querySelector("button[type=submit]");
    button.disabled=true;
    try {
        const name=document.getElementById("studentName").value.trim();
        const email=document.getElementById("studentEmail").value.trim();
        const booking=await api("bookings","POST",{...bookingDetails,name,email});
        sessionStorage.setItem("roomBookingLookup", JSON.stringify({booking:booking.bookingNumber,email:booking.email}));
        window.location.href="status.html";
    }catch(e){
        formMessage.textContent=e.message;
        formMessage.className="message error";
    }finally{button.disabled=false;}
});
