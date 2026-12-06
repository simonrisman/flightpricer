/* One Eastern Time clock for every page that includes this file.
   Paint immediately, then wake on the next minute. A second include
   does not add another timer. */
(function (root) {
  var LAG_MS = 50;

  function nextDelay(now) {
    return (60000 - (now % 60000)) + LAG_MS;
  }

  function formatEastern(date) {
    return new Intl.DateTimeFormat("en-GB", {
      timeZone: "America/New_York",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).format(date);
  }

  function paint(doc, date) {
    var node = doc.getElementById("clock-time");
    if (!node) return;
    node.textContent = formatEastern(date);
  }

  function bind(host) {
    if (host.window.__farewatchClock) return host.window.__farewatchClock;
    var timer = 0;

    function arm() {
      if (timer) host.clearTimeout(timer);
      timer = host.setTimeout(tick, nextDelay(host.now()));
    }

    function tick() {
      timer = 0;
      paint(host.document, new Date(host.now()));
      arm();
    }

    function sync() {
      paint(host.document, new Date(host.now()));
      arm();
    }

    host.document.addEventListener("visibilitychange", function () {
      if (host.document.visibilityState === "visible") sync();
    });
    host.window.addEventListener("focus", sync);
    sync();

    var api = {
      nextDelay: nextDelay,
      formatEastern: formatEastern,
      sync: sync,
    };
    host.window.__farewatchClock = api;
    return api;
  }

  root.FareWatchClock = {
    nextDelay: nextDelay,
    formatEastern: formatEastern,
    bind: bind,
  };

  if (root.document && root.document.getElementById && root.setTimeout) {
    bind({
      window: root,
      document: root.document,
      setTimeout: root.setTimeout.bind(root),
      clearTimeout: root.clearTimeout.bind(root),
      now: function () { return Date.now(); },
    });
  }
})(typeof window !== "undefined" ? window : this);
