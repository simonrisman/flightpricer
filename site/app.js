const ORIGIN_KEY = "flightpricer.origin";
const DEFAULT_REPO = "simonrisman/flightpricer";
const MAIN_ORIGINS = ["BOS", "EWR", "JFK"];
const FB = window.FareBoard;

const state = {
  config: null,
  latest: { routes: [], currency: "USD" },
  status: null,
  histories: {},
  open: {},
  origin: "JFK",
};

function currencyOf() {
  return (state.latest && state.latest.currency) || (state.config && state.config.settings && state.config.settings.currency) || "USD";
}

function latestRoute(id) {
  return ((state.latest && state.latest.routes) || []).find(function (route) {
    return route.id === id;
  });
}

function routeRows(route) {
  const saved = latestRoute(route.id);
  return ((saved && saved.searches) || []).filter(function (row) {
    return row.origin === state.origin;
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
  const node = document.getElementById("action-msg");
  if (node) node.textContent = message || "";
}

function readOrigin() {
  try {
    const saved = localStorage.getItem(ORIGIN_KEY);
    if (saved === "bos") return "BOS";
    if (saved === "nyc") return "JFK";
    if (MAIN_ORIGINS.indexOf(saved) !== -1) return saved;
  } catch (err) {
    /* keep the default airport */
  }
  return "JFK";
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

function datesNote(fare, count) {
  const bits = [];
  const nights = FB.nightsBetween(fare.depart, fare["return"]);
  if (nights) bits.push(nights + (nights === 1 ? " night" : " nights"));
  if (count) bits.push(count + (count === 1 ? " fare" : " fares"));
  const stamp = FB.boardStamp(fare.fetched_at);
  if (stamp) bits.push("upd " + stamp);
  return bits.join(" · ");
}

function windowText(route) {
  const start = route.depart_window && route.depart_window.start;
  const end = route.depart_window && route.depart_window.end;
  if (!start || !end) return "No dates";
  return "Window " + FB.boardRange(start, end);
}

function destCode(route, fare) {
  if (fare && fare.dest) return fare.dest;
  return (route.destinations && route.destinations[0]) || "";
}

function toBoardRow(route) {
  const rows = routeRows(route);
  const fare = headlineFare(route);
  const code = destCode(route, fare);
  const origin = (fare && fare.origin) || state.origin;
  const nights = typeof nightsLabel === "function" ? nightsLabel(route) : "";
  return {
    id: route.id,
    destination: route.label,
    code: code,
    flight: origin + "-" + (code || "-"),
    flightNote: fare && fare.airline ? fare.airline : "Any carrier",
    dates: fare ? FB.boardRange(fare.depart, fare["return"]) : windowText(route),
    datesNote: fare ? datesNote(fare, rows.length) : nights || "No fare saved yet",
    price: fare ? FB.money(fare.price, currencyOf()) : "-",
    priceNote: fare ? FB.priceNote(fare, currencyOf()) : "",
    priceTone: fare && typeof fare.delta === "number" && fare.delta < 0 ? "delta-down" : fare && fare.delta > 0 ? "delta-up" : "",
    status: FB.statusOf(fare, { paused: route.active === false }),
    level: routeLevel(route, fare),
    paused: route.active === false,
    open: !!state.open[route.id],
    renderPanel: function (panel) { fillPanel(route, panel); },
    onToggle: function (open) { state.open[route.id] = open; },
  };
}

function bindOriginPicker() {
  const host = document.getElementById("origin-picker");
  if (!host || !FB) return;
  FB.originPicker(host, {
    id: "origin",
    label: "From",
    value: state.origin,
    options: MAIN_ORIGINS.map(function (code) {
      return { value: code, label: code + "   " + FB.cityName(code) };
    }),
    onChange: function (code) {
      state.origin = code;
      try {
        localStorage.setItem(ORIGIN_KEY, state.origin);
      } catch (err) {
        /* the board still switches for this view */
      }
      render();
    },
  });
}

function paintClock() {
  const node = document.getElementById("clock-time");
  if (!node) return;
  node.textContent = new Intl.DateTimeFormat("en-GB", {
    timeZone: "America/New_York",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date());
}

function routeLevel(route, fare) {
  const history = state.histories[route.id];
  return FB.priceLevel({
    points: (history && history.points) || [],
    origin: state.origin,
    window: route.depart_window,
    price: fare ? fare.price : null,
    currency: currencyOf(),
  });
}

function renderHeader() {
  const title = (state.config && state.config.settings && state.config.settings.dashboard_title) || "FareWatch";
  const brand = document.getElementById("brand");
  if (brand) brand.textContent = title;
  document.title = title + " · " + state.origin;
  const codeNode = document.getElementById("board-code");
  if (codeNode) codeNode.textContent = state.origin;
  const eyebrow = document.getElementById("eyebrow");
  if (eyebrow) eyebrow.textContent = FB.cityName(state.origin);
  const coverage = document.getElementById("coverage");
  if (!coverage) return;
  let note = "Cheapest saved round trip from " + FB.cityName(state.origin) + " (" + state.origin + "). Open a row for every saved fare.";
  const generated = state.latest && state.latest.generated_at;
  if (generated) note += " Updated " + FB.formatWhenShort(generated) + " ET.";
  const run = state.status || {};
  if (run.state === "degraded") note += " Some dates failed on the last scrape.";
  else if (run.state === "failed") note += " The last scrape failed.";
  coverage.textContent = note;
}

function cheapestByDay(history) {
  const map = new Map();
  ((history && history.points) || []).forEach(function (point) {
    const origin = String(point.key || "").split("|")[1];
    if (origin !== state.origin) return;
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
  const prices = points.map(function (point) { return point[1]; });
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
  ctx.strokeStyle = "#7eb6ff";
  ctx.lineWidth = 1.5;
  ctx.stroke();
  ctx.fillStyle = "#ffffff";
  ctx.font = "600 13px Helvetica Neue, Helvetica, Arial, sans-serif";
  ctx.fillText(FB.money(min, currencyOf()), 4, height - 2);
  ctx.fillText(FB.money(max, currencyOf()), Math.max(4, width - 72), 12);
}

function drawWhenReady(canvas, series, attempt) {
  requestAnimationFrame(function () {
    if (!canvas.isConnected) return;
    if ((canvas.clientWidth || 0) < 20 && attempt < 6) {
      drawWhenReady(canvas, series, attempt + 1);
      return;
    }
    drawSparkline(canvas, series);
  });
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
  return left + " - " + right;
}

function clamp(value, low, high) {
  return Math.min(high, Math.max(low, value));
}

function renderWindowBar(route, today) {
  const now = startOfDay(today || new Date());
  const rangeStart = startOfMonth(now);
  const rangeEnd = addMonths(rangeStart, 12);
  const total = daysBetween(rangeStart, rangeEnd);
  const windowStart = parseISODate(route.depart_window && route.depart_window.start);
  const windowEnd = parseISODate(route.depart_window && route.depart_window.end);
  const bar = FB.el("div", { class: "year-bar" });
  const caption = FB.el("div", { class: "year-bar-label" });
  const title = "Next 12 months, " + monthLabel(rangeStart) + " " + rangeStart.getFullYear() + " - " + monthLabel(new Date(rangeEnd - 86400000)) + " " + (rangeEnd.getFullYear() === rangeStart.getFullYear() ? rangeEnd.getFullYear() : new Date(rangeEnd - 86400000).getFullYear());
  caption.append(FB.el("span", {}, [title]));
  const nights = typeof nightsLabel === "function" ? nightsLabel(route) : "";
  if (windowStart && windowEnd) {
    caption.append(FB.el("span", {}, ["Window " + prettyRange(windowStart, windowEnd) + (nights ? " · " + nights : "")]));
  }
  const track = FB.el("div", {
    class: "year-bar-track",
    role: "img",
    "aria-label": route.label + " watched window " + (windowStart && windowEnd ? prettyRange(windowStart, windowEnd) : "not set") + (nights ? ", " + nights : "") + " on the next 12 months. Today is " + now.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" }) + ".",
  });
  if (windowStart && windowEnd && total > 0) {
    const leftDays = clamp(daysBetween(rangeStart, windowStart), 0, total);
    const rightDays = clamp(daysBetween(rangeStart, new Date(windowEnd.getFullYear(), windowEnd.getMonth(), windowEnd.getDate() + 1)), 0, total);
    if (rightDays > leftDays) {
      const mark = FB.el("div", { class: "year-bar-window" });
      mark.style.left = ((leftDays / total) * 100).toFixed(3) + "%";
      mark.style.width = (((rightDays - leftDays) / total) * 100).toFixed(3) + "%";
      track.append(mark);
    }
  }
  if (now >= rangeStart && now < rangeEnd && total > 0) {
    const todayMark = FB.el("div", { class: "year-bar-today", title: "Today" });
    todayMark.style.left = ((clamp(daysBetween(rangeStart, now), 0, total) / total) * 100).toFixed(3) + "%";
    track.append(todayMark);
  }
  const months = FB.el("div", { class: "year-bar-months" });
  for (let index = 0; index < 12; index += 1) {
    months.append(FB.el("span", {}, [monthLabel(addMonths(rangeStart, index))]));
  }
  bar.append(caption, track, months);
  return bar;
}

function fillChart(route) {
  const chartHost = document.getElementById("chart-" + route.id);
  if (!chartHost || chartHost.dataset.drawn === "1") return;
  chartHost.dataset.drawn = "1";
  const series = cheapestByDay(state.histories[route.id]);
  if (!series.length) {
    chartHost.append(FB.el("p", { class: "chart-empty" }, ["History starts after the first successful scrape."]));
    return;
  }
  const canvas = FB.el("canvas", { class: "spark", "aria-label": "Cheapest saved fare by day for " + route.label + " from " + state.origin });
  chartHost.append(FB.el("p", { class: "meta" }, ["Cheapest saved fare by day"]), canvas);
  drawWhenReady(canvas, series, 0);
}

function fillPanel(route, panel) {
  const rows = routeRows(route);
  const nights = typeof nightsLabel === "function" ? nightsLabel(route) : "";
  const level = routeLevel(route, headlineFare(route));
  const levelNote = FB.el("p", { class: "level-note" }, [level.text]);
  const intro = FB.el("p", { class: "how" }, [
    "Every departure in this window is paired with each trip length" + (nights ? " (" + nights + ")" : "") + ". These are the prices saved from " + state.origin + ".",
  ]);
  let windowBar = null;
  try {
    windowBar = renderWindowBar(route);
  } catch (err) {
    windowBar = FB.el("p", { class: "how" }, ["Could not draw the date window."]);
  }
  const chart = FB.el("div", { class: "chart-wrap", id: "chart-" + route.id });
  const prices = FB.renderPrices(rows, currencyOf(), { routeLabel: route.label });
  panel.replaceChildren(levelNote, intro, windowBar, chart, prices);
  fillChart(route);
}

function render() {
  renderHeader();
  const host = document.getElementById("routes");
  const routes = (state.config ? state.config.routes : (state.latest.routes || [])).filter(function (route) {
    return (route.origins || []).indexOf(state.origin) !== -1;
  });
  FB.mount(host, {
    label: "Departures from " + FB.cityName(state.origin),
    banner: "",
    sub: "Round trip · " + currencyOf(),
    empty: "No departures from " + state.origin + ".",
    rows: routes.map(toBoardRow),
  });
}

async function boot() {
  state.origin = readOrigin();
  const coverage = document.getElementById("coverage");
  if (coverage) coverage.textContent = "Loading saved fares…";
  paintClock();
  setInterval(paintClock, 30000);
  bindOriginPicker();
  paintAccountNav();
  try {
    const loaded = await Promise.all([loadConfig(), loadJson("data/latest.json"), loadJson("data/status.json")]);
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
    return FB.el("a", { href: href }, [text]);
  }
  if (session && session.user) {
    host.append(link("/me", "My routes"));
    if (session.user.role === "admin") host.append(link("/admin", "Admin"));
    const button = FB.el("button", { type: "button" }, ["Log out"]);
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
