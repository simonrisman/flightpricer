document.addEventListener("DOMContentLoaded", async function () {
  const fp = window.FlightPricer;
  const session = fp ? await fp.session : { user: null, csrf: "" };
  if (!session.user) {
    location.href = "/login?next=/me";
    return;
  }
  const error = document.getElementById("form-error");
  const form = document.getElementById("watch-form");
  const list = document.getElementById("destinations");
  const add = document.getElementById("add-dest");
  const routes = document.getElementById("routes");

  function showError(message) {
    if (error) error.textContent = message || "";
  }

  function row(dest) {
    const wrap = document.createElement("div");
    wrap.className = "dest-row";
    function labeled(text, input) {
      const label = document.createElement("label");
      label.append(document.createTextNode(text));
      label.append(input);
      return label;
    }
    const code = document.createElement("input");
    code.maxLength = 3;
    code.required = true;
    code.placeholder = "BOG";
    code.autocapitalize = "characters";
    code.value = dest && dest.dest ? dest.dest : "";
    code.setAttribute("aria-label", "Destination");
    const start = document.createElement("input");
    start.type = "date";
    start.required = true;
    start.value = dest && dest.start ? dest.start : "";
    const end = document.createElement("input");
    end.type = "date";
    end.required = true;
    end.value = dest && dest.end ? dest.end : "";
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "secondary";
    remove.textContent = "Remove";
    remove.addEventListener("click", function () {
      wrap.remove();
      syncAdd();
    });
    wrap.append(labeled("To", code), labeled("Start", start), labeled("End", end), remove);
    return wrap;
  }

  function syncAdd() {
    if (add) add.disabled = list.children.length >= 5;
  }

  add.addEventListener("click", function () {
    if (list.children.length >= 5) return;
    list.append(row(null));
    syncAdd();
  });

  function money(amount) {
    if (amount == null) return "—";
    return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(amount);
  }

  function pretty(iso) {
    const parts = String(iso || "").slice(0, 10).split("-").map(Number);
    if (parts.length < 3 || !parts[0]) return iso || "—";
    return new Intl.DateTimeFormat("en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" }).format(
      new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]))
    );
  }

  function when(iso) {
    if (!iso) return "No successful update yet";
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "No successful update yet";
    return new Intl.DateTimeFormat("en-US", {
      timeZone: "America/New_York",
      month: "short",
      day: "numeric",
      year: "numeric",
      hour: "numeric",
      minute: "2-digit",
      timeZoneName: "short",
    }).format(date);
  }

  function renderCard(item) {
    const fare = item.cheapest;
    const card = document.createElement("article");
    card.className = "route";
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "route-summary";
    toggle.setAttribute("aria-expanded", "false");
    const name = document.createElement("span");
    name.className = "route-name";
    name.textContent = item.label || item.dest;
    const price = document.createElement("strong");
    price.className = "route-price";
    price.textContent = fare ? money(fare.price) : "—";
    const dates = document.createElement("span");
    dates.className = "fare-dates";
    dates.textContent = fare
      ? pretty(fare.depart) + (fare["return"] ? " – " + pretty(fare["return"]) : "") + " · " + fare.origin + " → " + fare.dest + " · " + when(fare.fetched_at)
      : "No fare saved yet";
    const age = document.createElement("span");
    age.className = "fare-age";
    const uncovered = item.uncovered || [];
    if (!uncovered.length) {
      age.textContent = "Covered by the main scrape, so these dates are not fetched again.";
    } else {
      const states = uncovered.map(function (job) { return job.status; }).join(", ");
      age.textContent = "Outside the main window: " + states + ".";
    }
    toggle.append(name, price, dates, age);
    const edit = document.createElement("div");
    edit.className = "route-edit";
    edit.hidden = true;
    const how = document.createElement("p");
    how.className = "how";
    const nights = (item.trip_length_days || []).length
      ? item.trip_length_days[0] + "–" + item.trip_length_days[item.trip_length_days.length - 1] + " nights"
      : "";
    how.textContent = "Window " + pretty(item.start) + " – " + pretty(item.end) + (nights ? " · " + nights : "") + ".";
    const fareList = document.createElement("div");
    fareList.className = "fare-list";
    (item.searches || []).forEach(function (search) {
      const fareCard = document.createElement("article");
      fareCard.className = "fare" + (search.stale ? " stale" : "");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "fare-toggle";
      button.setAttribute("aria-expanded", "false");
      const farePrice = document.createElement("strong");
      farePrice.className = "fare-price";
      farePrice.textContent = money(search.price);
      const fareWhen = document.createElement("span");
      fareWhen.className = "fare-when";
      fareWhen.textContent = pretty(search.depart) + (search["return"] ? " – " + pretty(search["return"]) : "");
      const meta = document.createElement("span");
      meta.className = "fare-meta";
      meta.textContent = search.origin + " → " + search.dest + (search.source === "main" ? " · from the main list" : " · your scrape");
      const body = document.createElement("div");
      body.className = "fare-body";
      body.hidden = true;
      const facts = document.createElement("dl");
      facts.className = "fare-detail";
      [
        ["Price", money(search.price)],
        ["Departure", pretty(search.depart)],
        ["Return", search["return"] ? pretty(search["return"]) : "—"],
        ["From", search.origin],
        ["To", search.dest],
        ["Updated", when(search.fetched_at)],
      ].forEach(function (pair) {
        const dt = document.createElement("dt");
        dt.textContent = pair[0];
        const dd = document.createElement("dd");
        dd.textContent = pair[1];
        facts.append(dt, dd);
      });
      const links = document.createElement("div");
      links.className = "links fare-links";
      if (search.google_url) {
        const google = document.createElement("a");
        google.href = search.google_url;
        google.target = "_blank";
        google.rel = "noopener noreferrer";
        google.textContent = "Google Flights";
        links.append(google);
      }
      const capital = document.createElement("a");
      capital.href = "https://travel.capitalone.com/";
      capital.target = "_blank";
      capital.rel = "noopener noreferrer";
      capital.textContent = "Capital One";
      links.append(capital);
      body.append(facts, links);
      button.addEventListener("click", function () {
        const willOpen = body.hidden;
        body.hidden = !willOpen;
        button.setAttribute("aria-expanded", willOpen ? "true" : "false");
      });
      button.append(farePrice, fareWhen, meta);
      fareCard.append(button, body);
      fareList.append(fareCard);
    });
    edit.append(how);
    if ((item.searches || []).length) edit.append(fareList);
    toggle.addEventListener("click", function () {
      const willOpen = edit.hidden;
      edit.hidden = !willOpen;
      toggle.setAttribute("aria-expanded", willOpen ? "true" : "false");
    });
    card.append(toggle, edit);
    return card;
  }

  function paint(data) {
    form.elements.origin.value = data.origin || "";
    list.replaceChildren();
    (data.destinations || []).forEach(function (dest) { list.append(row(dest)); });
    if (!list.children.length) list.append(row(null));
    syncAdd();
    routes.replaceChildren.apply(routes, (data.destinations || []).map(renderCard));
  }

  const loaded = await fetch("/api/me/routes", { cache: "no-store", credentials: "same-origin" });
  if (loaded.status === 401) {
    location.href = "/login?next=/me";
    return;
  }
  paint(loaded.ok ? await loaded.json() : { origin: "", destinations: [] });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    showError("");
    const destinations = Array.from(list.children).map(function (wrap) {
      const inputs = wrap.querySelectorAll("input");
      return { dest: inputs[0].value, start: inputs[1].value, end: inputs[2].value };
    }).filter(function (item) { return item.dest || item.start || item.end; });
    const response = await fetch("/api/me/routes", {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrf || "" },
      body: JSON.stringify({ origin: form.elements.origin.value, destinations: destinations }),
    });
    let data = {};
    try {
      data = await response.json();
    } catch (err) {
      data = {};
    }
    if (!response.ok) {
      showError(data.error || "Could not save.");
      return;
    }
    paint(data);
  });
});
