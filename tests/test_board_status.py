"""Status tags on the departures board.

A price point is the cheapest fare saved on one scrape day for a route,
origin, and departure inside the date window. "Low fare" requires at least
20 of those days, a first-to-last span of at least 14 days, and a current
price at or below the nearest-rank 20th percentile. "On sale" and "Best"
are not tags.
"""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[1]


def board(expression: str):
    script = f"""
const fs = require("fs");
const vm = require("vm");
const window = {{}};
vm.runInNewContext(fs.readFileSync("site/board.js", "utf8"), {{ window }});
const FB = window.FareBoard;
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


def status(fare, extra="null"):
    return board(f"FB.statusOf({json.dumps(fare)}, {extra})")


def test_change_tags_come_from_the_stored_delta():
    assert status({"price": 388, "delta": -15})["code"] == "Price drop"
    assert status({"price": 450, "delta": 20})["code"] == "Price up"
    assert status({"price": 400, "delta": 0})["code"] == ""
    assert status({"price": 400, "delta": None})["code"] == "New"


def test_on_sale_and_best_are_not_status_tags():
    fare = {
        "price": 250,
        "delta": -30,
        "best_ever": 250,
        "hit_target": True,
    }
    assert status(fare)["code"] == "Price drop"
    unchanged = {"price": 250, "delta": 0, "best_ever": 250, "hit_target": True}
    assert status(unchanged)["code"] == ""
    codes = {"Price drop", "Price up", "Stale", "New", "Delayed", "Live", "Wait", "Paused", "No fare", ""}
    for delta in (-5, 0, 5, None):
        result = status({"price": 300, "delta": delta, "best_ever": 100, "hit_target": True})
        assert result["code"] in codes
        assert result["code"] not in {"On sale", "Best", "Steady"}


def test_stale_and_personal_job_states():
    assert status({"price": 300, "delta": -10, "stale": True})["code"] == "Stale"
    assert status(None, '{"jobStatus":"pending"}')["code"] == "Wait"
    assert status(None, '{"jobStatus":"running"}')["code"] == "Live"
    assert status(None, '{"jobStatus":"failed"}')["code"] == "Delayed"
    assert status(None)["code"] == "No fare"
    assert status({"price": 300, "delta": 0}, '{"paused":true}')["code"] == "Paused"


def _days(count, start="2026-01-01"):
    year, month, day = (int(part) for part in start.split("-"))
    from datetime import date, timedelta

    first = date(year, month, day)
    return [(first + timedelta(days=offset)).isoformat() for offset in range(count)]


def test_same_day_date_pairs_count_as_one_price():
    points = []
    for day in _days(5):
        for offset in range(8):
            points.append({"date": day, "price": 400 + offset, "origin": "JFK", "depart": "2027-03-01"})
    result = board(
        "FB.priceLevel("
        + json.dumps({"points": points, "origin": "JFK", "price": 100, "window": {"start": "2027-03-01", "end": "2027-03-21"}})
        + ")"
    )
    assert result["count"] == 5
    assert result["tag"] is None
    assert result["text"] == "Not enough history to judge (5 prices since Jan 1)."


def test_span_and_count_thresholds():
    short_span = board(
        "FB.judgePriceLevel("
        + json.dumps({
            "count": 20,
            "spanDays": 13,
            "since": "2026-11-23",
            "prices": list(range(300, 320)),
            "price": 300,
        })
        + ")"
    )
    assert short_span["tag"] is None
    assert short_span["text"] == "Not enough history to judge (20 prices since Nov 23, spanning 13 days)."

    few = board(
        "FB.judgePriceLevel("
        + json.dumps({
            "count": 6,
            "spanDays": 30,
            "since": "2026-12-01",
            "prices": [100, 110, 120, 130, 140, 150],
            "price": 100,
        })
        + ")"
    )
    assert few["tag"] is None
    assert few["text"] == "Not enough history to judge (6 prices since Dec 1)."

    none = board('FB.judgePriceLevel({"count":0,"spanDays":0,"prices":[],"price":100})')
    assert none["tag"] is None
    assert none["text"] == "Not enough history to judge (no price history for this route)."


def test_low_fare_is_the_nearest_rank_20th_percentile():
    prices = list(range(1, 21))
    base = {
        "count": 20,
        "spanDays": 19,
        "since": "2026-01-01",
        "prices": prices,
        "currency": "USD",
    }
    at = board("FB.judgePriceLevel(" + json.dumps({**base, "price": 4}) + ")")
    assert at["tag"] == "Low fare"
    assert at["text"] == "Low fare: $4 is at or below 80% of 20 prices saved for this route since Jan 1."
    above = board("FB.judgePriceLevel(" + json.dumps({**base, "price": 5}) + ")")
    assert above["tag"] is None
    assert above["text"] == "$5 is above the cheapest 20% of 20 prices saved for this route since Jan 1."


def test_price_level_filters_origin_and_departure_window():
    days = _days(20)
    points = []
    for index, day in enumerate(days):
        points.append({"date": day, "price": 100 + index, "key": f"bog|JFK|BOG|2027-03-0{1 + (index % 9)}|2027-03-12"})
        points.append({"date": day, "price": 50, "key": "bog|BOS|BOG|2027-03-01|2027-03-12"})
        points.append({"date": day, "price": 10, "origin": "JFK", "depart": "2027-06-01"})
    result = board(
        "FB.priceLevel("
        + json.dumps({
            "points": points,
            "origin": "JFK",
            "price": 103,
            "window": {"start": "2027-03-01", "end": "2027-03-21"},
        })
        + ")"
    )
    assert result["count"] == 20
    assert result["spanDays"] == 19
    assert result["tag"] == "Low fare"


def test_saved_history_does_not_qualify_yet():
    """The committed fare history is still shorter than the Low fare rule."""
    script = r"""
const fs = require("fs");
const vm = require("vm");
const window = {};
vm.runInNewContext(fs.readFileSync("site/board.js", "utf8"), { window });
const FB = window.FareBoard;
const config = JSON.parse(fs.readFileSync("site/data/config.json", "utf8"));
const latest = JSON.parse(fs.readFileSync("site/data/latest.json", "utf8"));
const qualified = [];
for (const route of config.routes) {
  const history = JSON.parse(fs.readFileSync("site/data/history/" + route.id + ".json", "utf8"));
  const live = latest.routes.find((item) => item.id === route.id);
  for (const origin of route.origins) {
    const prices = (live.searches || []).filter((row) => row.origin === origin && typeof row.price === "number").map((row) => row.price);
    const current = prices.length ? Math.min.apply(null, prices) : null;
    const result = FB.priceLevel({
      points: history.points,
      origin: origin,
      price: current,
      window: route.depart_window,
    });
    if (result.tag) qualified.push(origin + " " + route.id);
  }
}
process.stdout.write(JSON.stringify(qualified));
"""
    completed = subprocess.run(["node", "-e", script], cwd=ROOT, check=True, capture_output=True, text=True)
    assert json.loads(completed.stdout) == []
