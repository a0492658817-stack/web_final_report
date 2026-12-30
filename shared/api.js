async function api(path, method = "GET", data) {
    const options = {method, cache: "no-store"};
    if (data !== undefined) {
        options.headers = {"Content-Type":"application/json"};
        options.body = JSON.stringify(data);
    }
    const response = await fetch("/api/" + path, options);
    const json = await response.json();
    if (response.status === 401 && path.startsWith("admin/") && path !== "admin/login" && location.pathname.startsWith("/admin/")) {
        location.replace("/admin/login.html");
    }
    if (!response.ok) throw new Error(json.error || "Request failed.");
    return json;
}
