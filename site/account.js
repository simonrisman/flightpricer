const sessionPromise = loadSession();
window.FlightPricer = { session: sessionPromise, post: postJson };

function loadSession() {
  return fetch("/api/session", { cache: "no-store", credentials: "same-origin" }).then(function (response) {
    if (!response.ok) return { user: null, csrf: "" };
    return response.json();
  });
}

function postJson(url, body, csrf) {
  return fetch(url, {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf || "" },
    body: JSON.stringify(body || {}),
  }).then(async function (response) {
    let data = {};
    try {
      data = await response.json();
    } catch (err) {
      data = {};
    }
    return { ok: response.ok, status: response.status, data: data };
  });
}

function safeNext(value) {
  if (!value || value.charAt(0) !== "/" || value.charAt(1) === "/" || value.charAt(1) === "\\") return "/me";
  return value;
}

function paintNav(session) {
  const host = document.getElementById("account-nav");
  if (!host) return;
  host.replaceChildren();
  function link(href, text) {
    const node = document.createElement("a");
    node.href = href;
    node.textContent = text;
    return node;
  }
  host.append(link("/", "Dashboard"));
  if (session.user) {
    host.append(link("/me", "My routes"));
    if (session.user.role === "admin") host.append(link("/admin", "Admin"));
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Log out";
    button.addEventListener("click", async function () {
      await postJson("/api/logout", {}, session.csrf);
      location.href = "/";
    });
    host.append(button);
    return;
  }
  host.append(link("/login", "Sign in"));
  host.append(link("/request", "Request access"));
}

function field(form, name) {
  return form.elements[name] ? form.elements[name].value : "";
}

document.addEventListener("DOMContentLoaded", async function () {
  const session = await sessionPromise;
  paintNav(session);
  const page = document.body.dataset.page;
  const error = document.getElementById("form-error");
  const note = document.getElementById("form-note");
  function showError(message) {
    if (error) error.textContent = message || "";
  }
  function showNote(message) {
    if (note) note.textContent = message || "";
  }
  const form = document.getElementById("auth-form");
  if (form) {
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      showError("");
      showNote("");
      const button = form.querySelector("button[type=submit]");
      if (button) button.disabled = true;
      try {
        if (page === "login") {
          const result = await postJson(
            "/api/login",
            { email: field(form, "email"), password: field(form, "password") },
            session.csrf
          );
          if (!result.ok) {
            showError(result.data.error || "Could not sign in.");
            return;
          }
          const params = new URLSearchParams(location.search);
          location.href = safeNext(params.get("next") || (result.data.user && result.data.user.role === "admin" ? "/admin" : "/me"));
          return;
        }
        if (page === "request") {
          const result = await postJson(
            "/api/access-requests",
            { name: field(form, "name"), email: field(form, "email"), note: field(form, "note") },
            session.csrf
          );
          if (!result.ok) {
            showError(result.data.error || "Could not send the request.");
            return;
          }
          const card = document.getElementById("request-card") || form.closest(".auth-card");
          const title = document.createElement("h2");
          title.className = "auth-confirm-title";
          title.textContent = result.data.status === "pending" ? "Access already requested" : "Request sent";
          const message = document.createElement("p");
          message.className = "note";
          message.textContent = result.data.message || "You'll get an email once it's approved.";
          const signin = document.createElement("p");
          signin.className = "note";
          const link = document.createElement("a");
          link.href = "/login";
          link.textContent = "Already have an account? Sign in";
          signin.append(link);
          if (card) {
            card.replaceChildren(title, message, signin);
          } else {
            form.replaceWith(title, message);
          }
          return;
        }
        if (page === "forgot") {
          const result = await postJson("/api/account/forgot", { email: field(form, "email") }, session.csrf);
          if (!result.ok) {
            showError(result.data.error || "Could not send the email.");
            return;
          }
          showNote(result.data.message || "Check your email.");
          return;
        }
        if (page === "setup" || page === "reset") {
          const token = new URLSearchParams(location.search).get("token") || "";
          if (!token) {
            showError("This link is missing a token.");
            return;
          }
          const path = page === "setup" ? "/api/account/setup" : "/api/account/reset";
          const result = await postJson(
            path,
            { token: token, password: field(form, "password"), confirm: field(form, "confirm") },
            session.csrf
          );
          if (!result.ok) {
            showError(result.data.error || "Could not save the password.");
            return;
          }
          location.href = "/me";
        }
      } finally {
        if (button) button.disabled = false;
      }
    });
  }
  if (page === "decide") {
    const card = document.querySelector("[data-token]");
    const token = card ? card.dataset.token : "";
    async function decide(action) {
      showError("");
      showNote("");
      const result = await postJson("/api/decide", { token: token, action: action }, session.csrf);
      if (!result.ok) {
        showError(result.data.error || "Could not update the request.");
        return;
      }
      showNote(action === "approve" ? "Approved. A setup link was emailed." : "Denied.");
    }
    const approve = document.getElementById("approve");
    const deny = document.getElementById("deny");
    if (approve) approve.addEventListener("click", function () { decide("approve"); });
    if (deny) deny.addEventListener("click", function () { decide("deny"); });
  }
  if (page === "admin-requests") {
    const host = document.getElementById("request-list");
    const response = await fetch("/api/admin/requests", { cache: "no-store", credentials: "same-origin" });
    const data = response.ok ? await response.json() : {};
    if (!response.ok) {
      if (host) host.textContent = (data && data.error) || "Could not load requests.";
      return;
    }
    const rows = data.requests || [];
    if (!rows.length) {
      if (host) host.textContent = "No requests yet.";
      return;
    }
    rows.forEach(function (row) {
      const card = document.createElement("article");
      card.className = "route";
      const title = document.createElement("strong");
      title.className = "route-name";
      title.textContent = row.name + " · " + row.email;
      const meta = document.createElement("p");
      meta.className = "note";
      meta.textContent = row.status + (row.note ? " · " + row.note : "");
      card.append(title, meta);
      if (row.status === "pending") {
        const actions = document.createElement("div");
        actions.className = "row-actions";
        const approve = document.createElement("button");
        approve.type = "button";
        approve.className = "primary";
        approve.textContent = "Approve";
        const deny = document.createElement("button");
        deny.type = "button";
        deny.className = "secondary";
        deny.textContent = "Deny";
        async function send(action) {
          const path = "/api/admin/requests/" + encodeURIComponent(row.id) + "/" + action;
          const result = await postJson(path, {}, session.csrf);
          if (!result.ok) {
            meta.textContent = result.data.error || "Could not update the request.";
            return;
          }
          location.reload();
        }
        approve.addEventListener("click", function () { send("approve"); });
        deny.addEventListener("click", function () { send("deny"); });
        actions.append(approve, deny);
        card.append(actions);
      } else if (row.needs_setup) {
        const actions = document.createElement("div");
        actions.className = "row-actions";
        const resend = document.createElement("button");
        resend.type = "button";
        resend.className = "secondary";
        resend.textContent = "Resend setup email";
        resend.addEventListener("click", async function () {
          resend.disabled = true;
          const result = await postJson("/api/admin/requests/" + encodeURIComponent(row.id) + "/resend", {}, session.csrf);
          resend.disabled = false;
          if (!result.ok) {
            meta.textContent = result.data.error || "Could not send the email.";
            return;
          }
          meta.textContent = "Setup email sent.";
        });
        actions.append(resend);
        card.append(actions);
      }
      host.append(card);
    });
  }
});

function paintBoardClock() {
  const node = document.getElementById("clock-time");
  if (!node) return;
  node.textContent = new Intl.DateTimeFormat("en-GB", {
    timeZone: "America/New_York",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date());
}
paintBoardClock();
setInterval(paintBoardClock, 30000);
