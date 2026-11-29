from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from scraper.config import load_config
from scraper.coverage import plan_destination, reused_searches
from server.db import ScrapeJob
from tests.accounts_support import LATEST, ROOT, csrf, invite, make_client


def put_routes(client: TestClient, token: str, origin: str, destinations: list[dict]):
    return client.put(
        "/api/me/routes",
        json={"origin": origin, "destinations": destinations},
        headers={"X-CSRF-Token": token},
    )


def test_personal_limits_are_enforced(tmp_path):
    client, mailer, _app = make_client(tmp_path)
    token = invite(client, mailer)
    codes = ["LIS", "OPO", "FAO", "FNC", "PDL", "TER"]
    too_many = [{"dest": code, "start": "2027-04-01", "end": "2027-04-10"} for code in codes]
    assert put_routes(client, token, "BOS", too_many).status_code == 400
    assert "5" in put_routes(client, token, "BOS", too_many).json()["error"]

    long_window = put_routes(client, token, "BOS", [{"dest": "LIS", "start": "2027-03-01", "end": "2027-04-01"}])
    assert long_window.status_code == 400
    assert "31" in long_window.json()["error"]

    two_origins = client.put(
        "/api/me/routes",
        json={"origin": ["BOS", "JFK"], "destinations": [{"dest": "LIS", "start": "2027-04-01", "end": "2027-04-10"}]},
        headers={"X-CSRF-Token": token},
    )
    assert two_origins.status_code == 400

    month = put_routes(client, token, "BOS", [{"dest": "LIS", "start": "2027-03-01", "end": "2027-03-31"}])
    assert month.status_code == 200, month.text
    assert month.json()["origin"] == "BOS"
    assert month.json()["destinations"][0]["dest"] == "LIS"


def test_overlap_reuses_main_fares_and_dedupes_the_rest(tmp_path):
    client, mailer, app = make_client(tmp_path)
    token = invite(client, mailer)
    covered = put_routes(
        client,
        token,
        "BOS",
        [{"dest": "BOG", "start": "2027-03-05", "end": "2027-03-12"}],
    )
    assert covered.status_code == 200, covered.text
    body = covered.json()["destinations"][0]
    assert body["cheapest"]["price"] == 374
    assert [row["price"] for row in body["searches"]] == [374]
    assert body["searches"][0]["source"] == "main"
    assert body["uncovered"] == []
    with app.state.SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ScrapeJob)) == 0

    partial = put_routes(
        client,
        token,
        "BOS",
        [{"dest": "BOG", "start": "2027-03-15", "end": "2027-04-10"}],
    )
    assert partial.status_code == 200, partial.text
    destination = partial.json()["destinations"][0]
    assert [row["price"] for row in destination["searches"]] == [400]
    assert destination["uncovered"] == [{"start": "2027-03-22", "end": "2027-04-10", "status": "pending", "error": None}]

    other = TestClient(app)
    invite(other, mailer, email="grace@example.com", name="Grace Hopper")
    other_token = csrf(other)
    again = put_routes(
        other,
        other_token,
        "BOS",
        [{"dest": "BOG", "start": "2027-03-15", "end": "2027-04-10"}],
    )
    assert again.status_code == 200, again.text
    with app.state.SessionLocal() as db:
        jobs = db.scalars(select(ScrapeJob)).all()
        assert len(jobs) == 1
        assert jobs[0].window_start.isoformat() == "2027-03-22"
        assert jobs[0].window_end.isoformat() == "2027-04-10"
        assert jobs[0].origin == "BOS"
        assert jobs[0].dest == "BOG"

    denied = client.post("/api/internal/jobs/claim", json={"origin": "BOS"})
    assert denied.status_code == 401
    claimed = client.post(
        "/api/internal/jobs/claim",
        json={"origin": "BOS", "limit": 5},
        headers={"Authorization": "Bearer scraper-test-token"},
    )
    assert claimed.status_code == 200, claimed.text
    job = claimed.json()["jobs"][0]
    assert job["window_start"] == "2027-03-22"
    assert job["trip_length_days"] == list(range(7, 16))
    personal = {
        "key": "personal|BOS|BOG|2027-03-25|2027-04-01",
        "origin": "BOS",
        "dest": "BOG",
        "depart": "2027-03-25",
        "return": "2027-04-01",
        "price": 510,
        "fetched_at": "2026-11-29T00:00:00Z",
    }
    done = client.post(
        f"/api/internal/jobs/{job['id']}/complete",
        json={"searches": [personal]},
        headers={"Authorization": "Bearer scraper-test-token"},
    )
    assert done.status_code == 200
    refreshed = client.get("/api/me/routes").json()["destinations"][0]
    prices = sorted(row["price"] for row in refreshed["searches"])
    assert prices == [400, 510]
    sources = {row["price"]: row["source"] for row in refreshed["searches"]}
    assert sources[400] == "main"
    assert sources[510] == "personal"


def test_main_window_plan_matches_config():
    config = load_config(ROOT / "config.yaml")
    inside = plan_destination(config, "BOS", "BOG", date(2027, 3, 5), date(2027, 3, 12))
    assert inside.uncovered == ()
    assert inside.covered[0].start == date(2027, 3, 5)
    partial = plan_destination(config, "BOS", "BOG", date(2027, 3, 15), date(2027, 4, 10))
    assert partial.covered[0].end == date(2027, 3, 21)
    assert partial.uncovered[0].start == date(2027, 3, 22)
    same = plan_destination(config, "BOS", "BOG", date(2027, 3, 15), date(2027, 4, 10))
    assert partial.fingerprint("BOS", partial.uncovered[0]) == same.fingerprint("BOS", same.uncovered[0])
    rows = reused_searches(LATEST, "BOS", "BOG", partial.covered)
    assert [row["price"] for row in rows] == [400]
    jfk = plan_destination(config, "JFK", "BOG", date(2027, 3, 5), date(2027, 3, 12))
    assert reused_searches(LATEST, "JFK", "BOG", jfk.covered)[0]["price"] == 500
