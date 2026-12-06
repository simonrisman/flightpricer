"""The header clock paints immediately and then on the minute.

There is one timer per page. A second start does not add another timeout.
"""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[1]


def clock(expression: str = "null"):
    script = f"""
const fs = require("fs");
const vm = require("vm");
const window = {{}};
vm.runInNewContext(fs.readFileSync("site/clock.js", "utf8"), {{ window }});
const result = ({expression});
process.stdout.write(JSON.stringify(result));
"""
    completed = subprocess.run(
        ["node", "-e", script],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(completed.stdout)


def test_delay_lands_just_after_the_next_minute():
    assert clock("window.FareWatchClock.nextDelay(0)") == 60050
    assert clock("window.FareWatchClock.nextDelay(39000)") == 21050
    assert clock("window.FareWatchClock.nextDelay(59999)") == 51


def test_eastern_time_stays_on_the_new_york_clock():
    shown = clock('window.FareWatchClock.formatEastern(new Date("2026-12-06T21:40:00Z"))')
    assert shown == "16:40"


def test_one_timer_paints_now_and_rearms_on_the_minute():
    shown = clock(r"""
(() => {
  const Clock = window.FareWatchClock;
  const timeouts = [];
  const pending = new Set();
  const doc = {
    visibilityState: "hidden",
    listeners: {},
    node: { textContent: "" },
    getElementById(id) { return id === "clock-time" ? this.node : null; },
    addEventListener(name, fn) {
      this.listeners[name] = this.listeners[name] || [];
      this.listeners[name].push(fn);
    },
  };
  const hostWindow = {
    listeners: {},
    addEventListener(name, fn) {
      this.listeners[name] = this.listeners[name] || [];
      this.listeners[name].push(fn);
    },
  };
  let now = Date.parse("2026-12-06T21:39:10Z");
  const host = {
    window: hostWindow,
    document: doc,
    setTimeout(fn, ms) {
      const id = timeouts.length + 1;
      timeouts.push({ id, ms, fn });
      pending.add(id);
      return id;
    },
    clearTimeout(id) { pending.delete(id); },
    now() { return now; },
  };
  function fire(entry) {
    pending.delete(entry.id);
    entry.fn();
  }
  Clock.bind(host);
  Clock.bind(host);
  const first = doc.node.textContent;
  const armed = pending.size;
  const listeners = doc.listeners.visibilitychange.length + hostWindow.listeners.focus.length;
  now = Date.parse("2026-12-06T21:40:05Z");
  fire(timeouts[0]);
  const afterTick = doc.node.textContent;
  doc.visibilityState = "hidden";
  doc.listeners.visibilitychange[0]();
  const whileHidden = doc.node.textContent;
  const pendingWhileHidden = pending.size;
  doc.visibilityState = "visible";
  now = Date.parse("2026-12-06T21:41:02Z");
  doc.listeners.visibilitychange[0]();
  hostWindow.listeners.focus[0]();
  return {
    first,
    delay: timeouts[0].ms,
    armed,
    listeners,
    afterTick,
    whileHidden,
    pendingWhileHidden,
    afterShow: doc.node.textContent,
    pending: pending.size,
  };
})()
""")
    assert shown["first"] == "16:39"
    assert shown["delay"] == 50050
    assert shown["armed"] == 1
    assert shown["listeners"] == 2
    assert shown["afterTick"] == "16:40"
    assert shown["whileHidden"] == "16:40"
    assert shown["pendingWhileHidden"] == 1
    assert shown["afterShow"] == "16:41"
    assert shown["pending"] == 1
