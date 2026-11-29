from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from server.app import create_app
from server.db import ScrapeJob
from server.mail import MemoryMailer
from server.settings import Settings

ROOT = Path(__file__).parents[1]

LATEST = {
    "generated_at": "2026-11-28T00:00:00Z",
    "currency": "USD",
    "routes": [
        {
            "id": "bog",
            "label": "Bogotá",
            "searches": [
                {
                    "key": "bog|BOS|BOG|2027-03-10|2027-03-17",
                    "route_id": "bog",
                    "origin": "BOS",
                    "dest": "BOG",
                    "depart": "2027-03-10",
                    "return": "2027-03-17",
                    "price": 374,
                    "fetched_at": "2026-11-28T00:00:00Z",
                    "stale": False,
                },
                {
                    "key": "bog|BOS|BOG|2027-03-20|2027-03-27",
                    "route_id": "bog",
                    "origin": "BOS",
                    "dest": "BOG",
                    "depart": "2027-03-20",
                    "return": "2027-03-27",
                    "price": 400,
                    "fetched_at": "2026-11-28T00:00:00Z",
                    "stale": False,
                },
                {
                    "key": "bog|JFK|BOG|2027-03-10|2027-03-17",
                    "route_id": "bog",
                    "origin": "JFK",
                    "dest": "BOG",
                    "depart": "2027-03-10",
                    "return": "2027-03-17",
                    "price": 500,
                    "fetched_at": "2026-11-28T00:00:00Z",
                    "stale": False,
                },
            ],
        }
    ],
}

QUEUE = {
    "updated_at": "2026-11-28T00:00:00Z",
    "run_id": "99",
    "run_url": "https://example.test/run/99",
    "legs": [
        {
            "route": "bog",
            "label": "Bogotá",
            "origin": "BOS",
            "dest": "BOG",
            "state": "running",
            "started_at": "2026-11-28T00:00:00Z",
            "finished_at": None,
        }
    ],
}


class Clock:
    def __init__(self) -> None:
        self.current = datetime.now(timezone.utc)

    def __call__(self) -> datetime:
        return self.current


def grab(text: str, kind: str) -> str:
    patterns = {
        "decision": r"/decide/([A-Za-z0-9_-]+)",
        "setup": r"/account/setup\?token=([A-Za-z0-9_-]+)",
        "reset": r"/account/reset\?token=([A-Za-z0-9_-]+)",
    }
    match = re.search(patterns[kind], text)
    assert match, text
    return match.group(1)


def make_settings(tmp_path: Path, **changes) -> Settings:
    data = tmp_path / "data"
    data.mkdir(exist_ok=True)
    (data / "latest.json").write_text(json.dumps(LATEST), encoding="utf-8")
    (data / "queue.json").write_text(json.dumps(QUEUE), encoding="utf-8")
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'app.db'}",
        session_secret="test-session-secret-value",
        data_dir=data,
        config_path=ROOT / "config.yaml",
        site_dir=ROOT / "site",
        app_base_url="http://testserver",
        owner_email="simon.risman@gmail.com",
        admin_email="simon.risman@gmail.com",
        admin_password="owner-password-12",
        admin_name="Simon Risman",
        admin_password_reset=False,
        resend_api_key="",
        email_from="",
        email_backend="memory",
        scraper_token="scraper-test-token",
        public_data_url="",
        queue_source_url="",
        cookie_secure=False,
        trust_proxy=False,
        environment="test",
        password_time_cost=1,
        password_memory_cost=8192,
    )
    return replace(settings, **changes)


def make_client(tmp_path: Path, **changes):
    mailer = MemoryMailer()
    app = create_app(make_settings(tmp_path, **changes), mailer)
    app.state.clock = Clock()
    return TestClient(app), mailer, app


def csrf(client: TestClient) -> str:
    return client.get("/api/session").json()["csrf"]


def post(client: TestClient, path: str, body: dict, token: str):
    return client.post(path, json=body, headers={"X-CSRF-Token": token})


def invite(client: TestClient, mailer: MemoryMailer, email: str = "ada@example.com", name: str = "Ada Lovelace") -> str:
    token = csrf(client)
    response = post(client, "/api/access-requests", {"name": name, "email": email, "note": "please"}, token)
    assert response.status_code == 200, response.text
    assert mailer.outbox[-1]["to"] == "simon.risman@gmail.com"
    decision = grab(mailer.outbox[-1]["text"], "decision")
    page = client.get(f"/decide/{decision}")
    assert page.status_code == 200
    assert name in page.text
    assert "&lt;" not in name
    approved = post(client, "/api/decide", {"token": decision, "action": "approve"}, token)
    assert approved.status_code == 200, approved.text
    setup = grab(mailer.outbox[-1]["text"], "setup")
    created = post(
        client,
        "/api/account/setup",
        {"token": setup, "password": "correct horse battery", "confirm": "correct horse battery"},
        token,
    )
    assert created.status_code == 200, created.text
    return token
