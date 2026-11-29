const ORIGIN_KEY = "flightpricer.origin";
const DEFAULT_REPO = "simonrisman/flightpricer";
const AIRPORTS = {
  JFK: "New York JFK",
  EWR: "Newark",
  LGA: "New York LGA",
  BOS: "Boston",
  BOG: "Bogotá",
  MDE: "Medellín",
  EZE: "Buenos Aires",
  CDG: "Paris",
  MAD: "Madrid",
  BCN: "Barcelona",
  SIN: "Singapore",
  TBS: "Tbilisi",
  PDL: "Ponta Delgada",
  FNC: "Funchal",
};

const state = {
  config: null,
  latest: { routes: [], currency: "USD" },
  status: null,
  histories: {},
  sorts: {},
  open: {},
  openFares: {},
  originGroup: "nyc",
};

function el(tag, attrs, children) {
  const node = document.createElement(tag);
  Object.entries(attrs || {}).forEach(function (pair) {
    const key = pair[0];
    const value = pair[1];
    if (value == null || value === false) return;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else node.setAttribute(key, value);
  });
  (children || []).forEach(function (child) {
    if (child == null || child === false) return;
    node.append(child.nodeType ? child : document.createTextNode(String(child)));
  });
  return node;
}
function currencyOf() {
  return (state.latest && state.latest.currency) || (state.config && state.config.settings && state.config.settings.currency) || "USD";
}

function money(amount) {
  if (amount == null || Number.isNaN(Number(amount))) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: currencyOf(),
    maximumFractionDigits: 0,
  }).format(amount);
}

function dateParts(iso) {
  const parts = String(iso || "").slice(0, 10).split("-").map(Number);
  if (parts.length < 3 || !parts[0]) return null;
  return new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
}

function prettyDate(iso) {
  const when = dateParts(iso);
  if (!when) return iso ? String(iso) : "—";
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  }).format(when);
}

function weekdayLabel(iso, style) {
  const when = dateParts(iso);
  if (!when) return "";
  return new Intl.DateTimeFormat("en-US", { weekday: style || "long", timeZone: "UTC" }).format(when);
}

function clock(value) {
  const match = String(value || "").match(/^(\d{1,2}):(\d{2})/);
  if (!match) return "";
  let hour = Number(match[1]);
  const suffix = hour >= 12 ? "PM" : "AM";
  hour = hour % 12 || 12;
  return hour + ":" + match[2] + " " + suffix;
}

function formatWhen(iso) {
  if (!iso) return "No successful update yet";
  const when = new Date(iso);
  if (Number.isNaN(when.getTime())) return "No successful update yet";
  const absolute = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  }).format(when);
  return absolute + " (" + relativeTime(when) + ")";
}

function formatWhenShort(iso) {
  if (!iso) return "Never";
  const when = new Date(iso);
  if (Number.isNaN(when.getTime())) return "Never";
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(when);
}

function relativeTime(when) {
  const minutes = Math.round((Date.now() - when.getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return minutes + " min ago";
  const hours = Math.round(minutes / 60);
  if (hours < 36) return hours + " hr ago";
  return Math.round(hours / 24) + " days ago";
}

function place(code) {
  return AIRPORTS[code] ? AIRPORTS[code] + " (" + code + ")" : code;
}
function stopsLabel(stops) {
  if (stops == null) return "—";
  if (stops === 0) return "Nonstop";
  if (stops === 1) return "1 stop";
  return stops + " stops";
}

function rowId(key) {
  return "row-" + String(key).replaceAll("|", "--");
}
function latestRoute(id) {
  return ((state.latest && state.latest.routes) || []).find(function (route) {
    return route.id === id;
  });
}

function originsForGroup() {
  return state.originGroup === "bos" ? ["BOS"] : ["JFK", "EWR"];
}

function routeRows(route) {
  const saved = latestRoute(route.id);
  const allowed = originsForGroup();
  return ((saved && saved.searches) || []).filter(function (row) {
    return allowed.indexOf(row.origin) !== -1;
  });
}

function dataUrl(path) {
  const local = location.hostname === "localhost" || location.hostname === "127.0.0.1";
  if (local) return path;
  return "https://raw.githubusercontent.com/" + DEFAULT_REPO + "/main/site/" + path;
}

async function loadJson(url) {
  const local = location.hostname === "localhost" || location.hostname === "127.0.0.1";
  const response = await fetch(dataUrl(url) + "?t=" + Date.now(), { cache: "no-store" });
  if (response.ok) return response.json();
  if (local) return null;
  const fallback = await fetch(url + "?t=" + Date.now(), { cache: "no-store" });
  if (!fallback.ok) return null;
  return fallback.json();
}

async function loadConfig() {
  const local = location.hostname === "localhost" || location.hostname === "127.0.0.1";
  if (!local && window.jsyaml) {
    try {
      const response = await fetch(
        "https://raw.githubusercontent.com/" + DEFAULT_REPO + "/main/config.yaml?t=" + Date.now(),
        { cache: "no-store" }
      );
      if (response.ok) {
        const parsed = jsyaml.load(await response.text(), { schema: jsyaml.CORE_SCHEMA });
        if (parsed && parsed.routes) return normalizeConfig(parsed);
      }
    } catch (err) {
      /* fall through to the copy published with the site */
    }
  }
  const fallback = await loadJson("data/config.json");
  if (!fallback) throw new Error("config.json is missing");
  return normalizeConfig(fallback);
}
function setAction(message) {
  document.getElementById("action-msg").textContent = message || "";
}
function syncOriginToggle() {
  document.querySelectorAll(".origin-toggle button").forEach(function (button) {
    const on = button.dataset.origin === (state.originGroup === "bos" ? "bos" : "nyc");
    button.setAttribute("aria-pressed", on ? "true" : "false");
  });
}

function renderHeader() {
  syncOriginToggle();
  const title = (state.config && state.config.settings && state.config.settings.dashboard_title) || "Flight Pricer";
  document.getElementById("title").textContent = title;
  document.title = title;
  const status = state.status || {};
  const coverage = document.getElementById("coverage");
  const cov = status.coverage;
  const cap = state.config && state.config.settings && state.config.settings.max_requests_per_run;
  let note = "Each city shows its cheapest saved fare, the trip dates for that fare, and when that price was fetched.";
  if (cap) {
    note += " Each airport-to-city pair, such as Boston–Bogotá, is its own job. The next pair starts when the previous one finishes.";
  } else if (cov && cov.total > cov.scheduled) {
    note += " A daily run refreshes " + cov.scheduled + " of " + cov.total + " searches, then continues through the rest.";
  }
  coverage.textContent = note;
}

function compareRows(a, b, key, dir) {
  const left = a[key];
  const right = b[key];
  const leftMissing = left == null || left === "";
  const rightMissing = right == null || right === "";
  if (leftMissing && rightMissing) return 0;
  if (leftMissing) return 1;
  if (rightMissing) return -1;
  let order = 0;
  if (typeof left === "number" && typeof right === "number") order = left - right;
  else order = String(left).localeCompare(String(right));
  return dir === "desc" ? -order : order;
}

function tripWhen(row) {
  const depart = weekdayLabel(row.depart, "short") + ", " + prettyDate(row.depart);
  if (!row["return"]) return depart;
  return depart + " – " + weekdayLabel(row["return"], "short") + ", " + prettyDate(row["return"]);
}

function detailRows(row) {
  const deltaText =
    row.delta == null
      ? "—"
      : (row.delta < 0 ? "↓ " : row.delta > 0 ? "↑ " : "") + money(Math.abs(row.delta)).replace("US", "");
  const best = row.best_ever == null ? "—" : money(row.best_ever) + (row.best_ever_date ? " · " + prettyDate(row.best_ever_date) : "");
  return [
    ["Price", money(row.price) + (row.stale ? " · last attempt failed" : "")],
    ["Departure", weekdayLabel(row.depart) + ", " + prettyDate(row.depart)],
    ["Departs", clock(row.depart_time) || "Time not saved yet"],
    ["Arrives", clock(row.arrive_time) || "—"],
    ["Return", row["return"] ? weekdayLabel(row["return"]) + ", " + prettyDate(row["return"]) : "—"],
    ["From", place(row.origin)],
    ["To", place(row.dest)],
    ["Airline", row.airline || "—"],
    ["Stops", stopsLabel(row.stops)],
    ["Duration", row.duration || "—"],
    ["Change", deltaText],
    ["Best", best],
    ["Updated", formatWhen(row.fetched_at)],
  ];
}

function skyscannerUrl(row) {
  if (!row.origin || !row.dest || !row.depart) return "";
  const params = new URLSearchParams({
    origin: row.origin,
    destination: row.dest,
    outboundDate: row.depart,
    cabinclass: "economy",
    adultsv2: "1",
    market: "US",
    locale: "en-US",
    currency: "USD",
  });
  if (row["return"]) params.set("inboundDate", row["return"]);
  return "https://skyscanner.net/g/referrals/v1/flights/day-view/?" + params.toString();
}

function renderFareCard(row) {
  const open = !!state.openFares[row.key];
  const card = el("article", { class: "fare" + (row.stale ? " stale" : ""), id: rowId(row.key) });
  const toggle = el(
    "button",
    { type: "button", class: "fare-toggle", "aria-expanded": open ? "true" : "false" },
    [
      el("strong", { class: "fare-price" }, [money(row.price)]),
      el("span", { class: "fare-when" }, [tripWhen(row)]),
      el("span", { class: "fare-meta" }, [
        row.origin + " → " + row.dest + " · Departs " + (clock(row.depart_time) || "time unavailable"),
      ]),
    ]
  );
  const detail = el("div", { class: "fare-body" });
  if (!open) detail.hidden = true;
  const facts = el("dl", { class: "fare-detail" });
  detailRows(row).forEach(function (pair) {
    facts.append(el("dt", {}, [pair[0]]), el("dd", {}, [pair[1]]));
  });
  const links = el("div", { class: "links fare-links" }, [
    row.google_url
      ? el("a", { href: row.google_url, target: "_blank", rel: "noopener noreferrer" }, ["Google Flights"])
      : null,
    el("a", { href: "https://travel.capitalone.com/", target: "_blank", rel: "noopener noreferrer" }, ["Capital One"]),
    skyscannerUrl(row)
      ? el("a", { href: skyscannerUrl(row), target: "_blank", rel: "noopener noreferrer" }, ["Skyscanner"])
      : null,
  ]);
  detail.append(facts, links);
  toggle.addEventListener("click", function () {
    const willOpen = detail.hidden;
    detail.hidden = !willOpen;
    state.openFares[row.key] = willOpen;
    toggle.setAttribute("aria-expanded", willOpen ? "true" : "false");
  });
  card.append(toggle, detail);
  return card;
}

function renderFareList(route, rows) {
  const sort = state.sorts[route.id] || { key: "price", dir: "asc" };
  const sorted = rows.slice().sort(function (a, b) {
    return compareRows(a, b, sort.key, sort.dir);
  });
  const columns = [
    ["price", "Price"],
    ["depart", "Date"],
    ["depart_time", "Departure time"],
  ];
  const bar = el(
    "div",
    { class: "fare-sort" },
    columns.map(function (column) {
      const active = sort.key === column[0];
      const arrow = active ? (sort.dir === "asc" ? " ↑" : " ↓") : "";
      return el("button", { type: "button", class: "secondary" + (active ? " active" : "") }, [column[1] + arrow]);
    })
  );
  const list = el("div", { class: "fare-list", id: "fares-" + route.id }, [bar].concat(sorted.map(renderFareCard)));
  bar.querySelectorAll("button").forEach(function (button, index) {
    button.addEventListener("click", function () {
      const key = columns[index][0];
      const current = state.sorts[route.id] || { key: "price", dir: "asc" };
      state.sorts[route.id] = {
        key: key,
        dir: current.key === key && current.dir === "asc" ? "desc" : "asc",
      };
      const holder = document.getElementById("fares-" + route.id);
      holder.replaceWith(renderFareList(route, rows));
    });
  });
  return list;
}

function cheapestByDay(history) {
  const allowed = originsForGroup();
  const map = new Map();
  ((history && history.points) || []).forEach(function (point) {
    const origin = String(point.key || "").split("|")[1];
    if (allowed.indexOf(origin) === -1) return;
    const previous = map.get(point.date);
    if (previous == null || point.price < previous) map.set(point.date, point.price);
  });
  return Array.from(map.entries()).sort(function (a, b) {
    return a[0].localeCompare(b[0]);
  });
}

function drawSparkline(canvas, points) {
  const width = canvas.clientWidth || 600;
  const height = 72;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.floor(width * ratio);
  canvas.height = Math.floor(height * ratio);
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  ctx.clearRect(0, 0, width, height);
  if (!points.length) return;
  const prices = points.map(function (point) {
    return point[1];
  });
  const min = Math.min.apply(null, prices);
  const max = Math.max.apply(null, prices);
  const span = max - min || 1;
  ctx.beginPath();
  points.forEach(function (point, index) {
    const x = points.length === 1 ? width / 2 : (index / (points.length - 1)) * (width - 8) + 4;
    const y = height - 16 - ((point[1] - min) / span) * (height - 28);
    if (index === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.strokeStyle = "#1f4d40";
  ctx.lineWidth = 2;
  ctx.stroke();
  ctx.fillStyle = "#5c675f";
  ctx.font = "12px Outfit, sans-serif";
  ctx.fillText(money(min), 4, height - 2);
  ctx.fillText(money(max), width - 72, 12);
}
function parseISODate(value) {
  if (!value) return null;
  const parts = String(value).split("-").map(Number);
  if (parts.length < 3 || parts.some(function (part) { return !part; })) return null;
  return new Date(parts[0], parts[1] - 1, parts[2]);
}

function asDate(value) {
  if (value instanceof Date && !isNaN(value.getTime())) return value;
  if (typeof value === "string") return parseISODate(value);
  return null;
}

function startOfMonth(day) {
  const value = asDate(day);
  if (!value) return startOfMonth(new Date());
  return new Date(value.getFullYear(), value.getMonth(), 1);
}

function addMonths(day, count) {
  const value = asDate(day);
  if (!value) return addMonths(new Date(), count);
  return new Date(value.getFullYear(), value.getMonth() + count, 1);
}

function startOfDay(day) {
  const value = asDate(day) || new Date();
  return new Date(value.getFullYear(), value.getMonth(), value.getDate());
}

function daysBetween(start, end) {
  return Math.round((startOfDay(end) - startOfDay(start)) / 86400000);
}

function monthLabel(day) {
  return day.toLocaleDateString("en-US", { month: "short" });
}

function prettyRange(start, end) {
  if (!start || !end) return "";
  const sameYear = start.getFullYear() === end.getFullYear();
  const left = start.toLocaleDateString("en-US", { month: "short", day: "numeric", year: sameYear ? undefined : "numeric" });
  const right = end.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  return left + " – " + right;
}

function clamp(value, low, high) {
  return Math.min(high, Math.max(low, value));
}

// Rolling 12 months starting on the first of this month, so the today marker
// and every currently configured 2027 window can sit on the same bar.
function renderWindowBar(route, today) {
  const now = startOfDay(today || new Date());
  const rangeStart = startOfMonth(now);
  const rangeEnd = addMonths(rangeStart, 12);
  const total = daysBetween(rangeStart, rangeEnd);
  const windowStart = parseISODate(route.depart_window && route.depart_window.start);
  const windowEnd = parseISODate(route.depart_window && route.depart_window.end);
  const bar = el("div", { class: "year-bar" });
  const caption = el("div", { class: "year-bar-label" });
  const title = "Next 12 months, " + monthLabel(rangeStart) + " " + rangeStart.getFullYear() + " – " + monthLabel(new Date(rangeEnd - 86400000)) + " " + (rangeEnd.getFullYear() === rangeStart.getFullYear() ? rangeEnd.getFullYear() : new Date(rangeEnd - 86400000).getFullYear());
  caption.append(el("span", {}, [title]));
  const nights = typeof nightsLabel === "function" ? nightsLabel(route) : "";
  if (windowStart && windowEnd) {
    caption.append(el("span", {}, ["Window " + prettyRange(windowStart, windowEnd) + (nights ? " · " + nights : "")]));
  }
  const track = el("div", {
    class: "year-bar-track",
    role: "img",
    "aria-label": route.label + " watched window " + (windowStart && windowEnd ? prettyRange(windowStart, windowEnd) : "not set") + (nights ? ", " + nights : "") + " on the next 12 months. Today is " + now.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) + ".",
  });
  if (windowStart && windowEnd && total > 0) {
    const leftDays = clamp(daysBetween(rangeStart, windowStart), 0, total);
    const rightDays = clamp(daysBetween(rangeStart, new Date(windowEnd.getFullYear(), windowEnd.getMonth(), windowEnd.getDate() + 1)), 0, total);
    if (rightDays > leftDays) {
      const mark = el("div", { class: "year-bar-window" });
      mark.style.left = ((leftDays / total) * 100).toFixed(3) + "%";
      mark.style.width = (((rightDays - leftDays) / total) * 100).toFixed(3) + "%";
      track.append(mark);
    }
  }
  if (now >= rangeStart && now < rangeEnd && total > 0) {
    const todayMark = el("div", { class: "year-bar-today", title: "Today" });
    todayMark.style.left = ((clamp(daysBetween(rangeStart, now), 0, total) / total) * 100).toFixed(3) + "%";
    track.append(todayMark);
  }
  const months = el("div", { class: "year-bar-months" });
  for (let index = 0; index < 12; index += 1) {
    months.append(el("span", {}, [monthLabel(addMonths(rangeStart, index))]));
  }
  bar.append(caption, track, months);
  return bar;
}

function headlineFare(route) {
  const rows = routeRows(route).filter(function (row) {
    return typeof row.price === "number";
  });
  if (!rows.length) return null;
  return rows.slice().sort(function (a, b) {
    return a.price - b.price || String(a.depart).localeCompare(String(b.depart));
  })[0];
}

function fillChart(route) {
  const chartHost = document.getElementById("chart-" + route.id);
  if (!chartHost || chartHost.dataset.drawn === "1") return;
  chartHost.dataset.drawn = "1";
  const series = cheapestByDay(state.histories[route.id]);
  if (!series.length) {
    chartHost.append(el("p", { class: "chart-empty" }, ["History starts after the first successful scrape."]));
    return;
  }
  const canvas = el("canvas", { class: "spark", "aria-label": "Cheapest saved fare by day for " + route.label });
  chartHost.append(el("p", { class: "meta" }, ["Cheapest saved fare by day"]), canvas);
  requestAnimationFrame(function () {
    drawSparkline(canvas, series);
  });
}

function renderRoute(route) {
  const rows = routeRows(route);
  const fare = headlineFare(route);
  const open = !!state.open[route.id];
  const card = el("article", { class: "route" + (route.active === false ? " paused" : ""), id: "route-" + route.id });
  const dates = fare
    ? tripWhen(fare) + " · " + fare.origin + " → " + fare.dest + " · " + formatWhen(fare.fetched_at)
    : "No fare saved yet";
  const nights = typeof nightsLabel === "function" ? nightsLabel(route) : "";
  const toggle = el("button", { type: "button", class: "route-summary", "aria-expanded": open ? "true" : "false" }, [
    el("span", { class: "route-name" }, [route.label + (route.active === false ? " · paused" : "")]),
    el("strong", { class: "route-price" }, [fare ? money(fare.price) : "—"]),
    el("span", { class: "fare-dates" }, [dates]),
    nights ? el("span", { class: "fare-age" }, [nights]) : null,
  ]);
  let windowBar = null;
  try {
    windowBar = renderWindowBar(route);
  } catch (err) {
    windowBar = el("p", { class: "year-bar-label" }, ["Could not draw the date window."]);
    if (typeof console !== "undefined") console.error(err);
  }
  const edit = el("div", { class: "route-edit", id: "edit-" + route.id });
  if (!open) edit.hidden = true;
  edit.append(
    el("p", { class: "how" }, [
      "Every departure in this window is paired with each trip length" + (nights ? " (" + nights + ")" : "") + ". The scheduled scrape saves these fares.",
    ]),
    el("div", { class: "chart-wrap", id: "chart-" + route.id })
  );
  if (rows.length) edit.append(renderFareList(route, rows));
  toggle.addEventListener("click", function () {
    const willOpen = edit.hidden;
    edit.hidden = !willOpen;
    state.open[route.id] = willOpen;
    toggle.setAttribute("aria-expanded", willOpen ? "true" : "false");
    if (willOpen) fillChart(route);
  });
  card.append(toggle, windowBar, edit);
  if (open) requestAnimationFrame(function () { fillChart(route); });
  return card;
}

function render() {
  renderHeader();
  const host = document.getElementById("routes");
  const routes = (state.config ? state.config.routes : (state.latest.routes || [])).filter(function (route) {
    const allowed = originsForGroup();
    return (route.origins || []).some(function (code) {
      return allowed.indexOf(code) !== -1;
    });
  });
  host.replaceChildren(el("div", { class: "route-list" }, routes.map(renderRoute)));
}

document.querySelectorAll(".origin-toggle button").forEach(function (button) {
  button.addEventListener("click", function () {
    state.originGroup = button.dataset.origin === "bos" ? "bos" : "nyc";
    try {
      localStorage.setItem(ORIGIN_KEY, state.originGroup);
    } catch (err) {
      /* the toggle still works for this page view */
    }
    render();
  });
});

async function boot() {
  try {
    const savedOrigin = localStorage.getItem(ORIGIN_KEY);
    if (savedOrigin === "bos" || savedOrigin === "nyc") state.originGroup = savedOrigin;
  } catch (err) {
    state.originGroup = "nyc";
  }
  paintAccountNav();
  try {
    const configPromise = loadConfig();
    const latestPromise = loadJson("data/latest.json");
    const statusPromise = loadJson("data/status.json");
    const loaded = await Promise.all([configPromise, latestPromise, statusPromise]);
    state.config = loaded[0];
    state.latest = loaded[1] || { routes: [], currency: "USD" };
    state.status = loaded[2];
    const ids = state.config.routes.map(function (route) { return route.id; });
    await Promise.all(
      ids.map(async function (id) {
        state.histories[id] = (await loadJson("data/history/" + id + ".json")) || { route_id: id, points: [] };
      })
    );
    render();
  } catch (err) {
    setAction("Could not load the dashboard." + (err && err.message ? " " + err.message : ""));
  }
}

async function paintAccountNav() {
  const host = document.getElementById("account-nav");
  if (!host) return;
  host.replaceChildren();
  let session = null;
  try {
    const response = await fetch("/api/session", { headers: { Accept: "application/json" }, cache: "no-store", credentials: "same-origin" });
    if (response.ok) session = await response.json();
  } catch (err) {
    session = null;
  }
  function link(href, text) {
    return el("a", { href: href }, [text]);
  }
  if (session && session.user) {
    host.append(link("/me", "My routes"));
    if (session.user.role === "admin") host.append(link("/admin", "Admin"));
    const button = el("button", { type: "button" }, ["Log out"]);
    button.addEventListener("click", async function () {
      await fetch("/api/logout", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": session.csrf || "" },
        body: "{}",
      });
      location.href = "/";
    });
    host.append(button);
    return;
  }
  if (session) {
    host.append(link("/login", "Sign in"), link("/request", "Request access"));
    return;
  }
  try {
    const response = await fetch("account.json", { cache: "no-store" });
    if (!response.ok) return;
    const data = await response.json();
    if (!data.url) return;
    const base = String(data.url).replace(/\/$/, "");
    host.append(link(base + "/login", "Sign in"), link(base + "/request", "Request access"));
  } catch (err) {
    /* the public dashboard still works without accounts */
  }
}

boot();
