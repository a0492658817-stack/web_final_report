


const params = new URLSearchParams(window.location.search);

const statusForm = document.getElementById("statusForm");
const bookingNumberInput = document.getElementById("bookingNumber");
const emailInput = document.getElementById("email");

const lookupMessage = document.getElementById("lookupMessage");
const bookingResult = document.getElementById("bookingResult");

let previousLookup = {};
try { previousLookup = JSON.parse(sessionStorage.getItem("roomBookingLookup") || "{}"); } catch (_) {}
bookingNumberInput.value = params.get("booking") || previousLookup.booking || "";
emailInput.value = params.get("email") || previousLookup.email || "";
sessionStorage.removeItem("roomBookingLookup");

function addDetail(list, label, value) {
    const row = document.createElement("div");

    const term = document.createElement("dt");
    term.textContent = label;

    const description = document.createElement("dd");
    description.textContent = value;

    row.append(term, description);
    list.append(row);
}

function displayBooking(booking) {
    bookingResult.replaceChildren();

    const title = document.createElement("h2");
    title.textContent = booking.roomId;

    const status = document.createElement("span");
    status.className =
        `status status-${booking.status.toLowerCase()}`;

    status.textContent = booking.status;

    const details = document.createElement("dl");
    details.className = "details-list";

    addDetail(details, "Booking Number", booking.bookingNumber);
    addDetail(details, "Date", booking.date);
    addDetail(details, "Time",
        `${booking.startTime} - ${booking.endTime}`);
    addDetail(details, "People", String(booking.people));
    addDetail(details, "Name", booking.name);

    const note = document.createElement("p");
    note.className = "hint";

    if (booking.status === "Pending") {
        note.textContent =
            "Your request is waiting for staff approval.";
    } else if (booking.status === "Confirmed") {
        note.textContent =
            "Your booking has been confirmed.";
    } else {
        note.textContent =
            "This booking has been cancelled.";
    }

    bookingResult.append(title, status, details, note);
    bookingResult.hidden = false;
}

let lookupVersion=0;
async function lookup(event) {
    event?.preventDefault();
    const version=++lookupVersion;
    const number=bookingNumberInput.value.trim(), email=emailInput.value.trim();
    if(!number||!email)return;
    try {
        const booking=await api("booking-status?"+new URLSearchParams({booking:number,email}));
        if(version!==lookupVersion)return;
        lookupMessage.textContent="";
        lookupMessage.className="message";
        displayBooking(booking);
    } catch(e) {
        if(version!==lookupVersion)return;
        bookingResult.hidden=true;
        lookupMessage.textContent=e.message;
        lookupMessage.className="message error";
    }
}
statusForm.addEventListener("submit",lookup);
if(bookingNumberInput.value && emailInput.value) statusForm.requestSubmit();
window.addEventListener("focus",()=>{if(!bookingResult.hidden)lookup();});
setInterval(()=>{if(!bookingResult.hidden)lookup();},15000);
