const AIRPORTS = {
  JFK: "New York JFK",
  EWR: "Newark",
  BOS: "Boston",
  BOG: "Bogotá",
  MDE: "Medellín",
  EZE: "Buenos Aires",
  CDG: "Paris",
  MAD: "Madrid",
  BCN: "Barcelona",
  TBS: "Tbilisi",
  PDL: "Ponta Delgada",
  FNC: "Funchal",
};
const ORIGIN_SHORT = { JFK: "JFK", EWR: "Newark", BOS: "Boston" };

function pairName(leg) {
  const origin = ORIGIN_SHORT[leg.origin] || leg.origin;
  const dest = AIRPORTS[leg.dest] || leg.dest;
  return origin + "–" + dest;
}

function ageOf(iso) {
  if (!iso) return "";
  const when = new Date(iso);
  if (Number.isNaN(when.getTime())) return "";
  const minutes = Math.round((Date.now() - when.getTime()) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return minutes + " min ago";
  const hours = Math.round(minutes / 60);
  if (hours < 36) return hours + " hr ago";
  return Math.round(hours / 24) + " days ago";
}

function legStatus(leg) {
  if (leg.state === "running") {
    const age = ageOf(leg.started_at);
    return age ? "scraping now · started " + age : "scraping now";
  }
  if (leg.state === "done") return "scraped " + (ageOf(leg.finished_at) || "just now");
  if (leg.state === "failed") return "failed " + (ageOf(leg.finished_at) || "just now");
  const age = ageOf(leg.finished_at);
  return age ? "waiting · last scraped " + age : "waiting";
}

function renderQueue(queue) {
  const legs = (queue && queue.legs) || [];
  const running = legs.filter(function (leg) { return leg.state === "running"; })[0];
  const next = legs.filter(function (leg) { return leg.state === "pending"; })[0];
  const box = document.createElement("div");
  box.className = "queue-card is-open";
  const panel = document.createElement("div");
  panel.className = "queue-panel";
  panel.id = "queue-panel";
  const head = document.createElement("div");
  head.className = "queue-head";
  const title = document.createElement("h2");
  title.textContent = "Scrape queue";
  head.append(title);
  if (queue && queue.run_url) {
    const link = document.createElement("a");
    link.href = queue.run_url;
    link.textContent = "Open the run";
    head.append(link);
  }
  panel.append(head);
  if (!legs.length) {
    const empty = document.createElement("p");
    empty.className = "queue-empty";
    empty.textContent = "The queue shows up here once a scrape starts.";
    panel.append(empty);
  } else {
    const now = document.createElement("p");
    now.className = "queue-now" + (running ? " is-live" : "");
    now.textContent = running ? "Now: " + pairName(running) : "Nothing is scraping right now.";
    const upcoming = document.createElement("p");
    upcoming.className = "queue-next";
    upcoming.textContent = next ? "Up next: " + pairName(next) : "Nothing is waiting.";
    const list = document.createElement("ol");
    list.className = "queue-list";
    legs.forEach(function (leg) {
      const item = document.createElement("li");
      item.className = "queue-leg " + (leg.state || "pending");
      const pair = document.createElement("span");
      pair.className = "queue-pair";
      pair.textContent = pairName(leg);
      const age = document.createElement("span");
      age.className = "queue-age";
      age.textContent = legStatus(leg);
      item.append(pair, age);
      list.append(item);
    });
    panel.append(now, upcoming, list);
  }
  box.append(panel);
  return box;
}

async function paint() {
  const host = document.getElementById("queue");
  if (!host) return;
  const response = await fetch("/api/admin/queue", { cache: "no-store", credentials: "same-origin" });
  let data = {};
  try {
    data = await response.json();
  } catch (err) {
    data = {};
  }
  if (!response.ok) {
    host.textContent = data.error || "The scrape queue is only available to the owner account.";
    return;
  }
  host.replaceChildren(renderQueue(data));
}

document.addEventListener("DOMContentLoaded", function () {
  paint();
  setInterval(paint, 60000);
});
