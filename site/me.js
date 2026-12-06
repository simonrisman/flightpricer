document.addEventListener("DOMContentLoaded", async function () {
  const fp = window.FlightPricer;
  const FB = window.FareBoard;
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
  const coverage = document.getElementById("coverage");
  const action = document.getElementById("action-msg");
  const openRows = {};
  let saved = { origin: "", destinations: [] };
  let selectedOrigin = "";

  function showError(message) {
    if (error) error.textContent = message || "";
  }

  function showAction(message) {
    if (action) action.textContent = message || "";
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

  function nightText(item) {
    const lengths = item.trip_length_days || [];
    if (!lengths.length) return "";
    if (lengths.length === 1) return lengths[0] + " nights";
    return lengths[0] + "-" + lengths[lengths.length - 1] + " nights";
  }

  function jobStatus(uncovered) {
    const states = (uncovered || []).map(function (job) { return job.status; });
    if (!states.length) return "";
    if (states.indexOf("running") !== -1) return "running";
    if (states.indexOf("pending") !== -1 && states.indexOf("done") === -1 && states.indexOf("failed") === -1) return "pending";
    if (states.indexOf("failed") !== -1) return "failed";
    if (states.indexOf("pending") !== -1) return "pending";
    return "";
  }

  function headline(searches) {
    const priced = (searches || []).filter(function (row) { return typeof row.price === "number"; });
    if (!priced.length) return null;
    return priced.slice().sort(function (a, b) {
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

  function originOptions(data) {
    const codes = [];
    if (data.origin) codes.push(String(data.origin).toUpperCase());
    (data.destinations || []).forEach(function (item) {
      (item.searches || []).forEach(function (search) {
        const code = search.origin ? String(search.origin).toUpperCase() : "";
        if (code && codes.indexOf(code) === -1) codes.push(code);
      });
    });
    return codes.map(function (code) {
      const city = FB.cityName(code);
      return { value: code, label: city && city !== code ? code + "   " + city : code };
    });
  }

  function fillPersonal(item, searches, panel) {
    const nights = nightText(item);
    const uncovered = item.uncovered || [];
    let coverageText = "These dates are already in the main scrape, so they are not fetched again.";
    if (uncovered.length) {
      coverageText = "Outside the main window: " + uncovered.map(function (job) { return job.status; }).join(", ") + ".";
    }
    const level = FB.priceLevel({ points: [], price: headline(searches) ? headline(searches).price : null, currency: "USD" });
    const how = FB.el("p", { class: "how" }, [
      "Window " + FB.boardRange(item.start, item.end) + (nights ? " · " + nights : "") + ". " + coverageText,
    ]);
    panel.replaceChildren(
      FB.el("p", { class: "level-note" }, [level.text]),
      how,
      FB.renderPrices(searches, "USD", { routeLabel: item.label || item.dest })
    );
  }

  function boardRows() {
    return (saved.destinations || []).map(function (item) {
      const searches = (item.searches || []).filter(function (search) {
        return !selectedOrigin || String(search.origin || selectedOrigin).toUpperCase() === selectedOrigin;
      });
      const fare = headline(searches);
      const code = item.dest;
      const origin = (fare && fare.origin) || selectedOrigin || saved.origin || "-";
      return {
        id: code,
        destination: item.label || code,
        code: item.label && String(item.label).toUpperCase() === String(code).toUpperCase() ? "" : code,
        flight: origin + "-" + code,
        flightNote: fare && fare.airline ? fare.airline : "Any carrier",
        dates: fare ? FB.boardRange(fare.depart, fare["return"]) : "Window " + FB.boardRange(item.start, item.end),
        datesNote: fare ? datesNote(fare, searches.length) : nightText(item) || "No fare saved yet",
        price: fare ? FB.money(fare.price, "USD") : "-",
        priceNote: fare ? FB.priceNote(fare, "USD") : "",
        priceTone: fare && typeof fare.delta === "number" && fare.delta < 0 ? "delta-down" : fare && fare.delta > 0 ? "delta-up" : "",
        status: FB.statusOf(fare, { jobStatus: fare ? "" : jobStatus(item.uncovered) }),
        level: FB.priceLevel({ points: [], price: fare ? fare.price : null, currency: "USD" }),
        open: !!openRows[code],
        renderPanel: function (panel) { fillPersonal(item, searches, panel); },
        onToggle: function (isOpen) { openRows[code] = isOpen; },
      };
    });
  }

  function paintBoard() {
    const city = selectedOrigin ? FB.cityName(selectedOrigin) : "";
    const codeNode = document.getElementById("board-code");
    if (codeNode) codeNode.textContent = selectedOrigin || "";
    if (coverage) {
      coverage.textContent = selectedOrigin
        ? "Your saved airport is " + selectedOrigin + (city && city !== selectedOrigin ? " (" + city + ")" : "") + ". Open a row for every date and price."
        : "Save an origin airport to put it on this board.";
    }
    FB.mount(routes, {
      label: selectedOrigin ? "Your departures from " + (city || selectedOrigin) : "Your departures",
      banner: "Your routes",
      sub: selectedOrigin ? selectedOrigin + (city && city !== selectedOrigin ? " · " + city : "") + " · Round trip" : "No airport saved",
      empty: "No departures yet. Save an origin and at least one destination below.",
      rows: selectedOrigin ? boardRows() : [],
    });
  }

  function mountPicker() {
    const options = originOptions(saved);
    if (selectedOrigin && options.every(function (option) { return option.value !== selectedOrigin; })) {
      selectedOrigin = options.length ? options[0].value : "";
    }
    FB.originPicker(document.getElementById("origin-picker"), {
      id: "account-origin",
      label: "Your airports",
      value: selectedOrigin,
      empty: "None saved",
      options: options,
      onChange: function (code) {
        selectedOrigin = code;
        paintBoard();
      },
    });
  }

  function paint(data) {
    saved = data || { origin: "", destinations: [] };
    selectedOrigin = saved.origin ? String(saved.origin).toUpperCase() : "";
    form.elements.origin.value = saved.origin || "";
    list.replaceChildren();
    (saved.destinations || []).forEach(function (dest) { list.append(row(dest)); });
    if (!list.children.length) list.append(row(null));
    syncAdd();
    mountPicker();
    paintBoard();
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
    showAction("");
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
    showAction("Saved.");
  });
});
