const staffLabel = document.querySelector(".topbar .staff");
if (staffLabel) {
    const wrapper = document.createElement("div");
    wrapper.className = "staff-actions";
    staffLabel.replaceWith(wrapper);
    wrapper.append(staffLabel);
    const logout = document.createElement("button");
    logout.className = "btn secondary logout";
    logout.textContent = "Sign out";
    logout.addEventListener("click", async () => {
        try { await api("admin/logout", "POST", {}); location.replace("login.html"); }
        catch(error) { notify(error.message, true); }
    });
    wrapper.append(logout);
}
const page = document.body.dataset.page;
const $ = id => document.getElementById(id);
let rooms = [], bookings = [], busy = false, requestVersion = 0;
const el = (tag, content, cls) => {
    const node = document.createElement(tag);
    if (content !== undefined) node.textContent = content;
    if (cls) node.className = cls;
    return node;
};
function notify(message, error=false) {
    $("notice").hidden = false;
    $("notice").className = error ? "error" : "";
    $("notice").textContent = message;
}
function badge(status) { return el("span",status,"badge "+status.toLowerCase()); }
function button(label, cls, action) {
    const b=el("button",label,"btn "+cls);
    b.type="button"; b.onclick=action; return b;
}
function table(target, headings, data, rowFn, empty) {
    target.replaceChildren();
    if (!data.length) { target.append(el("p",empty,"empty")); return; }
    const wrapper=el("div",undefined,"table-wrap"), t=el("table"), head=el("thead"), tr=el("tr");
    headings.forEach(h => {const th=el("th",h); th.scope="col"; tr.append(th);});
    head.append(tr); t.append(head);
    const body=el("tbody");
    data.forEach(item => {
        const row=el("tr");
        if(item.status==="Closed") row.className="closed-row";
        rowFn(item).forEach(value => {
            const cell=el("td");
            if(value instanceof Node) cell.append(value); else cell.textContent=value;
            row.append(cell);
        });
        body.append(row);
    });
    t.append(body); wrapper.append(t); target.append(wrapper);
}
function dateToday() {
    const now=new Date(); now.setMinutes(now.getMinutes()-now.getTimezoneOffset());
    return now.toISOString().slice(0,10);
}
function renderBookings(data, dashboard=false) {
    table($("bookingTable"),["Booking no.","Student","Room","Date / time","People","Status","Actions"],data,b=>{
        const contact=el("div",b.name); contact.append(el("small",b.email));
        const time=el("div",b.date); time.append(el("small",b.startTime+" – "+b.endTime));
        const actions=el("div",undefined,"actions");
        if (b.status==="Pending") actions.append(button("Confirm","success",()=>updateBooking(b,"Confirmed")));
        if (b.status!=="Cancelled") actions.append(button("Cancel","danger",()=>updateBooking(b,"Cancelled")));
        if (!actions.children.length) actions.textContent="—";
        return [b.bookingNumber,contact,b.roomId,time,String(b.people),badge(b.status),actions];
    },dashboard?"No pending requests yet.":"No bookings match the selected filters.");
}
async function mutate(path,data,message) {
    if(busy) return false;
    busy=true;
    document.querySelectorAll("main button").forEach(b=>b.disabled=true);
    try {
        await api(path,"PATCH",data);
        notify(message);
        await refresh();
        return true;
    } catch(e) { notify(e.message,true); return false; }
    finally {busy=false;document.querySelectorAll("main button").forEach(b=>b.disabled=false);}
}
async function updateBooking(b,status) {
    if(status==="Cancelled" && !window.confirm("Cancel booking "+b.bookingNumber+"?")) return;
    await mutate("admin/bookings/"+encodeURIComponent(b.bookingNumber),{status},"Booking "+b.bookingNumber+" is now "+status.toLowerCase()+".");
}
function renderDashboard() {
    const stats=$("stats"); stats.replaceChildren();
    const values=[
        ["Pending requests",bookings.filter(b=>b.status==="Pending").length,"pending"],
        ["Bookings today",bookings.filter(b=>b.date===dateToday()&&b.status!=="Cancelled").length,""],
        ["Closed rooms",rooms.filter(r=>r.status==="Closed").length,"closed"]
    ];
    values.forEach(([label,value,cls])=>{
        const card=el("article",undefined,"stat "+cls);
        card.append(el("span",label),el("strong",String(value)));stats.append(card);
    });
    renderBookings(bookings.filter(b=>b.status==="Pending").slice(0,8),true);
}
function renderRooms() {
    $("roomCount").textContent=rooms.length+" rooms";
    table($("roomTable"),["Room","Capacity","Status","Closure reason","Actions"],rooms,r=>{
        const name=el("div",r.name);name.append(el("small",r.id));
        const actions=el("div",undefined,"actions");
        if(r.status==="Closed") actions.append(button("Reopen","success",()=>mutate("admin/rooms/"+r.id,{status:"Available"} ,r.name+" reopened.")));
        else actions.append(button("Close room","danger",()=>openClose(r)));
        return [name,r.capacity+" people",badge(r.status),r.reason||"—",actions];
    },"No rooms found.");
}
let closingRoom;
function openClose(room) {
    closingRoom=room;
    $("closeForm").reset();
    $("closeError").hidden=true;
    $("closeRoomName").textContent=room.name;
    $("closeDialog").showModal();
}
async function refresh() {
    const version=++requestVersion;
    try {
        const query=page==="bookings"?new URLSearchParams(new FormData($("filters"))).toString():"";
        const [roomData,bookingData]=await Promise.all([api("rooms"),page==="rooms"?Promise.resolve([]):api("admin/bookings"+(query?"?"+query:""))]);
        if(version!==requestVersion)return;
        rooms=roomData;bookings=bookingData;
        if(page==="index") renderDashboard();
        if(page==="rooms") renderRooms();
        if(page==="bookings") {
            const select=$("filters").elements.room;
            const previous=select.value;
            select.replaceChildren(new Option("All rooms",""),...rooms.map(r=>new Option(r.name,r.id)));
            select.value=previous;
            renderBookings(bookings);
        }
    } catch(e) {if(version===requestVersion)notify(e.message,true);}
}
if (page==="bookings") {
    $("filters").addEventListener("change",refresh);
    $("filters").addEventListener("reset",()=>setTimeout(refresh,0));
    $("filters").addEventListener("submit",e=>{e.preventDefault();refresh();});
    $("refresh").onclick=refresh;
}
if(page==="rooms"){
    $("dismiss").onclick=()=>$("closeDialog").close();
    $("closeForm").onsubmit=async e=>{
        e.preventDefault();
        const reason=$("closeForm").elements.reason.value.trim();
        if(!reason){$("closeError").textContent="Please enter a closure reason."; $("closeError").hidden=false;return;}
        $("closeError").hidden=true;
        const room=closingRoom;
        if(await mutate("admin/rooms/"+room.id,{status:"Closed",reason},room.name+" closed.")) $("closeDialog").close();
        else { $("closeError").textContent=$("notice").textContent; $("closeError").hidden=false; }
    };
}
refresh();
window.addEventListener("focus",()=>{if(!busy)refresh();});
setInterval(()=>{if(!busy)refresh();},15000);
