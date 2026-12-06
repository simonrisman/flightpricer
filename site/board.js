/* Shared departures-board UI for the public dashboard and personal routes. */
(function () {
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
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
  const ORIGIN_CITIES = {
    BOS: "Boston",
    EWR: "Newark",
    JFK: "New York",
    LGA: "New York",
  };
  const pickerCleanups = new WeakMap();

  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    Object.entries(attrs || {}).forEach(function (pair) {
      const key = pair[0];
      const value = pair[1];
      if (value == null || value === false) return;
      if (key === "class") node.className = value;
      else if (key === "text") node.textContent = value;
      else node.setAttribute(key, String(value));
    });
    (children || []).forEach(function (child) {
      if (child == null || child === false) return;
      node.append(child.nodeType ? child : document.createTextNode(String(child)));
    });
    return node;
  }

  function replaceChildren(node, children) {
    node.replaceChildren();
    (children || []).forEach(function (child) {
      if (child) node.append(child);
    });
  }

  function dateParts(iso) {
    const parts = String(iso || "").slice(0, 10).split("-").map(Number);
    if (parts.length < 3 || !parts[0]) return null;
    return new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  }

  function prettyDate(iso) {
    const when = dateParts(iso);
    if (!when) return iso ? String(iso) : "-";
    return MONTHS[when.getUTCMonth()] + " " + when.getUTCDate() + ", " + when.getUTCFullYear();
  }

  function boardDay(iso) {
    const when = dateParts(iso);
    if (!when) return "";
    const day = String(when.getUTCDate()).padStart(2, "0");
    return DAYS[when.getUTCDay()] + " " + day + " " + MONTHS[when.getUTCMonth()];
  }

  function boardRange(depart, ret) {
    if (!depart) return "No dates";
    const left = boardDay(depart);
    const start = dateParts(depart);
    if (!ret || !start) return left;
    const end = dateParts(ret);
    const year = end ? String(end.getUTCFullYear()).slice(2) : String(start.getUTCFullYear()).slice(2);
    return left + " - " + boardDay(ret) + " " + year;
  }

  function nightsBetween(depart, ret) {
    const start = dateParts(depart);
    const end = dateParts(ret);
    if (!start || !end) return null;
    const nights = Math.round((end.getTime() - start.getTime()) / 86400000);
    return nights > 0 ? nights : null;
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
    if (!iso) return "";
    const when = new Date(iso);
    if (Number.isNaN(when.getTime())) return "";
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
    if (!iso) return "";
    const when = new Date(iso);
    if (Number.isNaN(when.getTime())) return "";
    return new Intl.DateTimeFormat("en-US", {
      timeZone: "America/New_York",
      month: "short",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
    }).format(when);
  }

  function boardStamp(iso) {
    const short = formatWhenShort(iso);
    return short ? short : "";
  }

  function relativeTime(when) {
    const minutes = Math.round((Date.now() - when.getTime()) / 60000);
    if (minutes < 1) return "just now";
    if (minutes < 60) return minutes + " min ago";
    const hours = Math.round(minutes / 60);
    if (hours < 36) return hours + " hr ago";
    return Math.round(hours / 24) + " days ago";
  }

  function money(amount, currency) {
    if (amount == null || Number.isNaN(Number(amount))) return "-";
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: currency || "USD",
      maximumFractionDigits: 0,
    }).format(amount);
  }

  function priceNote(fare, currency) {
    if (!fare || typeof fare.delta !== "number" || fare.delta === 0) return "";
    const sign = fare.delta < 0 ? "-" : "+";
    return sign + money(Math.abs(fare.delta), currency);
  }

  function cityName(code) {
    if (ORIGIN_CITIES[code]) return ORIGIN_CITIES[code];
    if (AIRPORTS[code]) return AIRPORTS[code];
    return code || "";
  }

  function place(code) {
    return AIRPORTS[code] ? AIRPORTS[code] + " (" + code + ")" : code || "-";
  }

  function stopsLabel(stops) {
    if (stops == null || stops === "") return "";
    const count = Number(stops);
    if (Number.isNaN(count)) return "";
    if (count === 0) return "Nonstop";
    if (count === 1) return "1 stop";
    return count + " stops";
  }

  function passLabel(row) {
    const detailed = row.airline || row.stops != null || row.duration || row.depart_time || row.arrive_time || row.google_url;
    return detailed ? "Itinerary" : "Date";
  }

  // Low fare uses one price per scrape day: the cheapest fare that day for this
  // route, origin, and a departure inside the date window. Same-day date pairs
  // count once, so a single scrape cannot invent a history.
  // A row is "Low fare" only when that series has at least 20 days, the first
  // and last of those days are at least 14 days apart, and the current price
  // is at or below the nearest-rank 20th percentile (index ceil(0.2 * n) - 1
  // of the daily prices sorted ascending). Otherwise there is no level tag.
  const LOW_FARE_MIN_POINTS = 20;
  const LOW_FARE_MIN_SPAN_DAYS = 14;

  function isoDay(value) {
    const text = String(value || "").slice(0, 10);
    return /^\d{4}-\d{2}-\d{2}$/.test(text) ? text : "";
  }

  function daysApart(start, end) {
    const left = dateParts(start);
    const right = dateParts(end);
    if (!left || !right) return 0;
    return Math.round((right.getTime() - left.getTime()) / 86400000);
  }

  function shortDay(iso) {
    const when = dateParts(iso);
    if (!when) return iso || "";
    return MONTHS[when.getUTCMonth()] + " " + when.getUTCDate();
  }

  function pointOrigin(point) {
    if (point.origin) return String(point.origin).toUpperCase();
    const parts = String(point.key || "").split("|");
    return parts.length > 1 ? parts[1].toUpperCase() : "";
  }

  function pointDepart(point) {
    const direct = isoDay(point.depart);
    if (direct) return direct;
    const parts = String(point.key || "").split("|");
    return parts.length > 3 ? isoDay(parts[3]) : "";
  }

  function percentileThreshold(prices) {
    const sorted = prices.slice().sort(function (a, b) { return a - b; });
    const index = Math.ceil(0.2 * sorted.length) - 1;
    return sorted[Math.max(0, index)];
  }

  function judgePriceLevel(spec) {
    const count = spec && spec.count ? spec.count : 0;
    const spanDays = spec && typeof spec.spanDays === "number" ? spec.spanDays : 0;
    const since = spec && spec.since ? spec.since : "";
    const prices = (spec && spec.prices) || [];
    const current = spec && spec.price;
    const currency = (spec && spec.currency) || "USD";
    const sinceLabel = since ? shortDay(since) : "";
    if (!count) {
      return { tag: null, text: "Not enough history to judge (no price history for this route)." };
    }
    const countLabel = count + (count === 1 ? " price" : " prices") + (sinceLabel ? " since " + sinceLabel : "");
    if (count < LOW_FARE_MIN_POINTS || spanDays < LOW_FARE_MIN_SPAN_DAYS || typeof current !== "number") {
      let text = "Not enough history to judge (" + countLabel;
      if (count >= LOW_FARE_MIN_POINTS && spanDays < LOW_FARE_MIN_SPAN_DAYS) {
        text += ", spanning " + spanDays + " days";
      }
      return { tag: null, text: text + ")." };
    }
    const threshold = percentileThreshold(prices);
    if (current <= threshold) {
      return {
        tag: "Low fare",
        text: "Low fare: " + money(current, currency) + " is at or below 80% of " + count + " prices saved for this route since " + sinceLabel + ".",
      };
    }
    return {
      tag: null,
      text: money(current, currency) + " is above the cheapest 20% of " + count + " prices saved for this route since " + sinceLabel + ".",
    };
  }

  function priceLevel(spec) {
    const origin = spec && spec.origin ? String(spec.origin).toUpperCase() : "";
    const windowStart = spec && spec.window && isoDay(spec.window.start);
    const windowEnd = spec && spec.window && isoDay(spec.window.end);
    const byDay = {};
    ((spec && spec.points) || []).forEach(function (point) {
      if (!point || typeof point.price !== "number" || Number.isNaN(point.price)) return;
      const day = isoDay(point.date);
      if (!day) return;
      if (origin && pointOrigin(point) !== origin) return;
      if (windowStart && windowEnd) {
        const depart = pointDepart(point);
        if (!depart || depart < windowStart || depart > windowEnd) return;
      }
      if (byDay[day] == null || point.price < byDay[day]) byDay[day] = point.price;
    });
    const days = Object.keys(byDay).sort();
    const prices = days.map(function (day) { return byDay[day]; });
    const judged = judgePriceLevel({
      count: prices.length,
      spanDays: prices.length ? daysApart(days[0], days[prices.length - 1]) : 0,
      since: days[0] || "",
      prices: prices,
      price: spec && spec.price,
      currency: spec && spec.currency,
    });
    judged.count = prices.length;
    judged.spanDays = prices.length ? daysApart(days[0], days[prices.length - 1]) : 0;
    judged.since = days[0] || "";
    return judged;
  }

  function statusOf(fare, extra) {
    const flags = extra || {};
    if (flags.paused) return { code: "Paused", tone: "muted" };
    if (!fare || typeof fare.price !== "number") {
      if (flags.jobStatus === "failed") return { code: "Delayed", tone: "outline" };
      if (flags.jobStatus === "running") return { code: "Live", tone: "mark" };
      if (flags.jobStatus === "pending") return { code: "Wait", tone: "outline" };
      return { code: "No fare", tone: "muted" };
    }
    if (fare.stale) return { code: "Stale", tone: "outline" };
    if (typeof fare.delta === "number" && fare.delta < 0) return { code: "Price drop", tone: "solid" };
    if (typeof fare.delta === "number" && fare.delta > 0) return { code: "Price up", tone: "outline" };
    if (fare.delta == null) return { code: "New", tone: "mark" };
    return { code: "", tone: "none" };
  }

  function domId(value) {
    return String(value || "row").replace(/[^A-Za-z0-9_-]/g, "") || "row";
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

  function fareLines(row, currency) {
    const trip = [];
    if (row.airline) trip.push(row.airline);
    const stops = stopsLabel(row.stops);
    if (stops) trip.push(stops);
    if (row.duration) trip.push(row.duration);
    if (row.depart_time) trip.push("Dep " + (clock(row.depart_time) || row.depart_time));
    if (row.arrive_time) trip.push("Arr " + (clock(row.arrive_time) || row.arrive_time));

    const meta = [passLabel(row)];
    if (row.source === "main") meta.push("Main list");
    else if (row.source === "personal") meta.push("Your scrape");
    const updated = formatWhen(row.fetched_at);
    if (updated) meta.push("Updated " + updated);
    if (typeof row.prev_price === "number") meta.push("Was " + money(row.prev_price, currency));
    if (typeof row.best_ever === "number") {
      let lowest = "Lowest saved " + money(row.best_ever, currency);
      if (row.best_ever_date) lowest += " on " + prettyDate(row.best_ever_date);
      meta.push(lowest);
    }
    if (row.hit_target) meta.push("Under target");
    if (row.last_attempt_at) meta.push("Last try " + (formatWhen(row.last_attempt_at) || row.last_attempt_at));
    return { trip: trip.join(" · "), meta: meta.join(" · ") };
  }

  function renderFareStrip(row, currency) {
    const status = statusOf(row);
    const nights = nightsBetween(row.depart, row["return"]);
    const article = el("article", { class: "fare-strip" + (row.stale ? " is-stale" : "") });
    const main = el("div", { class: "fare-strip-main" });
    const bits = [el("span", { class: "fare-when" }, [boardRange(row.depart, row["return"])])];
    if (nights) bits.push(el("span", { class: "fare-nights" }, [nights + (nights === 1 ? " night" : " nights")]));
    bits.push(el("span", { class: "fare-price" }, [money(row.price, currency)]));
    if (status.code) bits.push(el("span", { class: "status status-" + status.tone }, [status.code]));
    replaceChildren(main, bits);
    article.append(main);
    const lines = fareLines(row, currency);
    if (lines.trip) article.append(el("p", { class: "fare-line" }, [lines.trip]));
    if (lines.meta) article.append(el("p", { class: "fare-line" }, [lines.meta]));
    if (typeof row.delta === "number" && row.delta !== 0) {
      const sign = row.delta < 0 ? "-" : "+";
      article.append(el("p", { class: "fare-line " + (row.delta < 0 ? "delta-down" : "delta-up") }, [
        "Change " + sign + money(Math.abs(row.delta), currency) + " since the previous saved price",
      ]));
    }
    if (row.stale && row.error) {
      const details = el("details", { class: "fare-error" });
      details.append(el("summary", {}, ["Last attempt failed"]));
      details.append(el("p", {}, [String(row.error)]));
      article.append(details);
    } else if (row.stale) {
      article.append(el("p", { class: "fare-line" }, ["Last attempt failed. Showing the last saved price."]));
    }
    const links = el("div", { class: "links" });
    if (row.google_url) {
      links.append(el("a", { href: row.google_url, target: "_blank", rel: "noopener noreferrer" }, ["Google Flights"]));
    }
    links.append(el("a", { href: "https://travel.capitalone.com/", target: "_blank", rel: "noopener noreferrer" }, ["Capital One"]));
    const sky = skyscannerUrl(row);
    if (sky) links.append(el("a", { href: sky, target: "_blank", rel: "noopener noreferrer" }, ["Skyscanner"]));
    article.append(links);
    return article;
  }

  function renderPrices(rows, currency, options) {
    const label = (options && options.routeLabel) || "this city";
    const wrap = el("div", { class: "fare-block" });
    const list = (rows || []).filter(function (row) {
      return row && typeof row.price === "number";
    });
    if (!list.length) {
      wrap.append(el("p", { class: "how" }, ["No fare saved yet for " + label + "."]));
      return wrap;
    }
    let sort = { key: "price", dir: "asc" };
    let focusKey = "";
    const columns = [
      ["price", "Price"],
      ["depart", "Date"],
      ["depart_time", "Departs"],
    ];
    const count = el("p", { class: "fare-count" });
    const legend = el("p", { class: "fare-legend" }, [
      "Date is the calendar price. Itinerary means airline, stops, and times were saved for that date. A second, higher fare is not stored.",
    ]);
    const bar = el("div", { class: "fare-sort", role: "group", "aria-label": "Sort saved fares" });
    const scroll = el("div", { class: "fare-scroll", tabindex: "0", "aria-label": "All saved fares for " + label });

    function paint() {
      const sorted = list.slice().sort(function (a, b) {
        return compareRows(a, b, sort.key, sort.dir);
      });
      const itinerary = sorted.filter(function (row) { return passLabel(row) === "Itinerary"; }).length;
      const stale = sorted.filter(function (row) { return row.stale; }).length;
      const bits = [
        sorted.length + (sorted.length === 1 ? " saved fare" : " saved fares"),
        itinerary + " itinerary",
        (sorted.length - itinerary) + " date",
      ];
      if (stale) bits.push(stale + " stale");
      count.textContent = bits.join(" · ");
      const buttons = columns.map(function (column) {
        const active = sort.key === column[0];
        const arrow = active ? (sort.dir === "asc" ? " ↑" : " ↓") : "";
        const button = el("button", {
          type: "button",
          class: "secondary" + (active ? " active" : ""),
          "aria-pressed": active ? "true" : "false",
        }, [column[1] + arrow]);
        button.addEventListener("click", function () {
          if (sort.key === column[0]) sort = { key: column[0], dir: sort.dir === "asc" ? "desc" : "asc" };
          else sort = { key: column[0], dir: "asc" };
          focusKey = column[0];
          paint();
        });
        return button;
      });
      replaceChildren(bar, buttons);
      replaceChildren(scroll, sorted.map(function (row) { return renderFareStrip(row, currency); }));
      if (focusKey) {
        buttons.forEach(function (button, index) {
          if (columns[index][0] === focusKey) button.focus();
        });
      }
    }

    paint();
    wrap.append(count, legend, bar, scroll);
    return wrap;
  }

  function cell(label, className, children) {
    const node = el("span", { class: "cell " + className }, [
      el("span", { class: "cell-label" }, [label]),
    ]);
    (children || []).forEach(function (child) {
      if (child) node.append(child);
    });
    return node;
  }

  function renderDeparture(row) {
    const id = domId(row.id);
    const article = el("article", {
      class: "departure" + (row.paused ? " is-paused" : ""),
      id: "route-" + id,
    });
    const panelId = "panel-" + id;
    const open = !!row.open;
    const button = el("button", {
      type: "button",
      class: "departure-toggle",
      "aria-expanded": open ? "true" : "false",
      "aria-controls": panelId,
    });
    const badges = [];
    if (row.status && row.status.code) badges.push(row.status);
    if (row.level && row.level.tag) badges.push({ code: row.level.tag, tone: "mark" });
    const statusCell = el("span", { class: "status-row" });
    if (badges.length) {
      badges.forEach(function (badge) {
        statusCell.append(el("span", { class: "status status-" + badge.tone }, [badge.code]));
      });
    } else {
      statusCell.append(el("span", { class: "visually-hidden" }, ["None"]));
    }
    button.append(
      cell("Destination", "cell-dest", [
        el("span", { class: "dest-line" }, [
          el("span", { class: "dest-name" }, [row.destination || row.code || "-"]),
          row.code ? el("span", { class: "dest-code" }, [row.code]) : null,
        ]),
        el("span", { class: "chevron", "aria-hidden": "true" }),
      ]),
      cell("Flight", "cell-flight", [
        el("span", { class: "flight-pair" }, [row.flight || "-"]),
        row.flightNote ? el("span", { class: "flight-note" }, [row.flightNote]) : null,
      ]),
      cell("Dates", "cell-dates", [
        el("span", { class: "dates-main" }, [row.dates || "-"]),
        row.datesNote ? el("span", { class: "dates-note" }, [row.datesNote]) : null,
      ]),
      cell("Price", "cell-price", [
        el("span", { class: "price-main" }, [row.price || "-"]),
        row.priceNote ? el("span", { class: "price-note " + (row.priceTone || "") }, [row.priceNote]) : null,
      ]),
      cell("Status", "cell-status", [statusCell])
    );
    const panel = el("div", {
      class: "departure-panel",
      id: panelId,
      role: "region",
      "aria-label": "Saved fares for " + (row.destination || row.code || "this route"),
    });
    panel.hidden = !open;
    button.addEventListener("click", function () {
      const willOpen = panel.hidden;
      panel.hidden = !willOpen;
      button.setAttribute("aria-expanded", willOpen ? "true" : "false");
      article.classList.toggle("is-open", willOpen);
      if (willOpen && panel.dataset.ready !== "1") {
        panel.dataset.ready = "1";
        if (typeof row.renderPanel === "function") row.renderPanel(panel);
      }
      if (typeof row.onToggle === "function") row.onToggle(willOpen);
    });
    article.append(button, panel);
    if (open) {
      article.classList.add("is-open");
      panel.dataset.ready = "1";
      if (typeof row.renderPanel === "function") row.renderPanel(panel);
    }
    return article;
  }

  function mount(host, spec) {
    if (!host) return;
    const rows = (spec && spec.rows) || [];
    if (!rows.length) {
      host.replaceChildren(el("p", { class: "board-empty" }, [(spec && spec.empty) || "No departures on this board."]));
      return;
    }
    const frame = el("section", { class: "departures" });
    const heading = el("h2", { class: "visually-hidden", id: "departures-title" }, [(spec && spec.label) || "Departures"]);
    frame.setAttribute("aria-labelledby", "departures-title");
    const bannerText = spec && spec.banner;
    const subText = spec && spec.sub;
    const banner = bannerText || subText ? el("div", { class: "departures-banner" }) : null;
    if (banner && bannerText) banner.append(el("p", { class: "departures-banner-title" }, [bannerText]));
    if (banner && subText) banner.append(el("p", { class: "departures-banner-sub" }, [subText]));
    const head = el("div", { class: "departures-head", "aria-hidden": "true" });
    replaceChildren(head, [
      el("span", {}, ["Destination"]),
      el("span", {}, ["Flight"]),
      el("span", {}, ["Dates"]),
      el("span", { class: "head-price" }, ["Price"]),
      el("span", { class: "head-status" }, ["Status"]),
    ]);
    const hint = el("p", { class: "visually-hidden" }, [
      "Each row lists destination, flight, dates, price, and status. Activate a row to show every saved fare.",
    ]);
    const list = el("div", { class: "departures-list" });
    rows.forEach(function (row) { list.append(renderDeparture(row)); });
    frame.append(heading, hint);
    if (banner) frame.append(banner);
    frame.append(head, list);
    host.replaceChildren(frame);
  }

  function originPicker(host, spec) {
    if (!host) return;
    const previous = pickerCleanups.get(host);
    if (previous) previous();
    const options = (spec && spec.options) || [];
    let value = spec && spec.value;
    let open = false;
    let alive = true;
    const stem = (spec && spec.id) || "origin";
    const labelId = stem + "-label";
    const valueId = stem + "-value";
    const listId = stem + "-list";
    host.replaceChildren();

    function labelFor(code) {
      const found = options.find(function (option) { return option.value === code; });
      if (found) return found.label;
      return (spec && spec.empty) || "None saved";
    }

    const kicker = el("span", { class: "origin-picker-kicker", id: labelId }, [(spec && spec.label) || "From"]);
    const button = el("button", {
      type: "button",
      class: "origin-picker-button",
      "aria-haspopup": "listbox",
      "aria-expanded": "false",
      "aria-controls": listId,
    });
    const valueNode = el("span", { class: "origin-picker-value", id: valueId }, [labelFor(value)]);
    button.append(valueNode, el("span", { class: "origin-picker-caret", "aria-hidden": "true" }));
    button.setAttribute("aria-labelledby", labelId + " " + valueId);
    const list = el("ul", {
      class: "origin-picker-list",
      id: listId,
      role: "listbox",
      "aria-labelledby": labelId,
    });
    list.hidden = true;

    function paint() {
      valueNode.textContent = labelFor(value);
      list.replaceChildren();
      button.disabled = options.length === 0;
      options.forEach(function (option, index) {
        const selected = option.value === value;
        const item = el("li", {
          role: "option",
          id: listId + "-" + option.value,
          class: "origin-picker-option" + (selected ? " is-selected" : ""),
          "aria-selected": selected ? "true" : "false",
          tabindex: "-1",
        }, [option.label]);
        item.addEventListener("click", function () { choose(index); });
        item.addEventListener("keydown", function (event) { onOptionKey(event, index); });
        list.append(item);
      });
    }

    function setOpen(next) {
      open = !!next && options.length > 0;
      list.hidden = !open;
      button.setAttribute("aria-expanded", open ? "true" : "false");
      if (!open) return;
      const selected = list.querySelector('[aria-selected="true"]') || list.querySelector('[role="option"]');
      if (selected) selected.focus();
    }

    function choose(index) {
      const option = options[index];
      if (!option || option.value === value) {
        setOpen(false);
        button.focus();
        return;
      }
      value = option.value;
      paint();
      setOpen(false);
      button.focus();
      if (spec && spec.onChange) spec.onChange(option.value);
    }

    function move(index) {
      const next = list.children[index];
      if (next) next.focus();
    }

    function onOptionKey(event, index) {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        move(Math.min(options.length - 1, index + 1));
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        move(Math.max(0, index - 1));
      } else if (event.key === "Home") {
        event.preventDefault();
        move(0);
      } else if (event.key === "End") {
        event.preventDefault();
        move(options.length - 1);
      } else if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        choose(index);
      } else if (event.key === "Escape") {
        event.preventDefault();
        setOpen(false);
        button.focus();
      } else if (event.key === "Tab") {
        setOpen(false);
      }
    }

    button.addEventListener("click", function () { setOpen(!open); });
    button.addEventListener("keydown", function (event) {
      if (!options.length) return;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        setOpen(true);
      }
    });

    function onDoc(event) {
      if (!alive || !open) return;
      if (!host.contains(event.target)) setOpen(false);
    }
    document.addEventListener("pointerdown", onDoc);
    pickerCleanups.set(host, function () {
      alive = false;
      document.removeEventListener("pointerdown", onDoc);
    });
    host.append(kicker, button, list);
    paint();
  }

  window.FareBoard = {
    el: el,
    money: money,
    priceNote: priceNote,
    boardRange: boardRange,
    boardStamp: boardStamp,
    nightsBetween: nightsBetween,
    formatWhen: formatWhen,
    formatWhenShort: formatWhenShort,
    cityName: cityName,
    place: place,
    statusOf: statusOf,
    priceLevel: priceLevel,
    judgePriceLevel: judgePriceLevel,
    originPicker: originPicker,
    mount: mount,
    renderPrices: renderPrices,
  };
})();
