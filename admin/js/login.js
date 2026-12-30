const form = document.getElementById("loginForm");
const notice = document.getElementById("loginNotice");
form.addEventListener("submit", async e => {
    e.preventDefault();
    const button = form.querySelector("button");
    notice.hidden = true;
    button.disabled = true;
    try {
        await api("admin/login", "POST", {username: form.username.value.trim(), password: form.password.value});
        window.location.replace("index.html");
    } catch (error) {
        form.password.value = "";
        notice.textContent = error.message;
        notice.hidden = false;
    } finally { button.disabled = false; }
});
