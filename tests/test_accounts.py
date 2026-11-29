from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from server.mail import MemoryMailer
from server.settings import Settings
from tests.accounts_support import csrf, grab, invite, make_client, make_settings, post


def test_invite_login_logout_and_reset(tmp_path):
    client, mailer, app = make_client(tmp_path)
    token = invite(client, mailer)
    me = client.get("/api/session").json()
    assert me["user"]["email"] == "ada@example.com"
    assert me["user"]["role"] == "user"

    logged_out = post(client, "/api/logout", {}, token)
    assert logged_out.status_code == 200
    assert client.get("/api/me/routes").status_code == 401

    token = csrf(client)
    wrong = post(client, "/api/login", {"email": "ada@example.com", "password": "nope-nope-nope"}, token)
    missing = post(client, "/api/login", {"email": "nobody@example.com", "password": "nope-nope-nope"}, token)
    assert wrong.status_code == 401
    assert wrong.json()["error"] == missing.json()["error"]

    signed_in = post(client, "/api/login", {"email": "ada@example.com", "password": "correct horse battery"}, token)
    assert signed_in.status_code == 200
    post(client, "/api/logout", {}, token)

    token = csrf(client)
    forgot = post(client, "/api/account/forgot", {"email": "ada@example.com"}, token)
    assert forgot.status_code == 200
    quiet = post(client, "/api/account/forgot", {"email": "nobody@example.com"}, token)
    assert quiet.status_code == 200
    assert quiet.json()["message"] == forgot.json()["message"]
    assert mailer.outbox[-1]["to"] == "ada@example.com"
    reset_token = grab(mailer.outbox[-1]["text"], "reset")
    reused = post(
        client,
        "/api/account/reset",
        {"token": reset_token, "password": "a newer password", "confirm": "a newer password"},
        token,
    )
    assert reused.status_code == 200
    again = post(
        client,
        "/api/account/reset",
        {"token": reset_token, "password": "a newer password", "confirm": "a newer password"},
        token,
    )
    assert again.status_code == 400
    post(client, "/api/logout", {}, csrf(client))
    token = csrf(client)
    old = post(client, "/api/login", {"email": "ada@example.com", "password": "correct horse battery"}, token)
    assert old.status_code == 401
    new = post(client, "/api/login", {"email": "ada@example.com", "password": "a newer password"}, token)
    assert new.status_code == 200
    assert app.state.mailer is mailer


def test_reset_link_expires(tmp_path):
    client, mailer, app = make_client(tmp_path)
    token = invite(client, mailer)
    post(client, "/api/logout", {}, token)
    token = csrf(client)
    assert post(client, "/api/account/forgot", {"email": "ada@example.com"}, token).status_code == 200
    reset_token = grab(mailer.outbox[-1]["text"], "reset")
    app.state.clock.current += timedelta(hours=2)
    expired = post(
        client,
        "/api/account/reset",
        {"token": reset_token, "password": "another password", "confirm": "another password"},
        token,
    )
    assert expired.status_code == 400


def test_decision_link_is_single_use_and_names_are_escaped(tmp_path):
    client, mailer, _app = make_client(tmp_path)
    token = csrf(client)
    response = post(
        client,
        "/api/access-requests",
        {"name": "<Ada>", "email": "ada@example.com", "note": "line\n<script>"},
        token,
    )
    assert response.status_code == 200
    decision = grab(mailer.outbox[-1]["text"], "decision")
    page = client.get(f"/decide/{decision}")
    assert page.status_code == 200
    assert "<Ada>" not in page.text
    assert "&lt;Ada&gt;" in page.text
    assert "<script>" not in page.text
    assert post(client, "/api/decide", {"token": decision, "action": "deny"}, token).status_code == 200
    assert post(client, "/api/decide", {"token": decision, "action": "approve"}, token).status_code == 400
    assert "Denied" in mailer.outbox[-1]["subject"] or mailer.outbox[-1]["to"] == "ada@example.com"


def test_setup_link_is_single_use(tmp_path):
    client, mailer, _app = make_client(tmp_path)
    token = csrf(client)
    post(client, "/api/access-requests", {"name": "Ada", "email": "ada@example.com", "note": ""}, token)
    decision = grab(mailer.outbox[-1]["text"], "decision")
    post(client, "/api/decide", {"token": decision, "action": "approve"}, token)
    setup = grab(mailer.outbox[-1]["text"], "setup")
    body = {"token": setup, "password": "correct horse battery", "confirm": "correct horse battery"}
    assert post(client, "/api/account/setup", body, token).status_code == 200
    assert post(client, "/api/account/setup", body, token).status_code == 400


def test_login_is_rate_limited(tmp_path):
    client, _mailer, app = make_client(tmp_path, login_limit=3)
    token = csrf(client)
    for _ in range(3):
        response = post(client, "/api/login", {"email": "ada@example.com", "password": "not-a-password"}, token)
        assert response.status_code == 401
    blocked = post(client, "/api/login", {"email": "simon.risman@gmail.com", "password": "owner-password-12"}, token)
    assert blocked.status_code == 429
    app.state.clock.current += timedelta(minutes=16)
    allowed = post(client, "/api/login", {"email": "simon.risman@gmail.com", "password": "owner-password-12"}, token)
    assert allowed.status_code == 200
    assert allowed.json()["user"]["role"] == "admin"


def test_there_is_no_public_signup_and_csrf_is_required(tmp_path):
    client, _mailer, _app = make_client(tmp_path)
    signup = client.post("/api/signup", json={"email": "a@b.co", "password": "correct horse battery"})
    assert signup.status_code in {404, 405}
    missing = client.post("/api/login", json={"email": "simon.risman@gmail.com", "password": "owner-password-12"})
    assert missing.status_code == 403


def test_admin_queue_is_server_gated_and_absent_from_the_public_site(tmp_path):
    client, mailer, app = make_client(tmp_path)
    invite(client, mailer)
    assert client.get("/api/admin/queue").status_code == 403
    assert client.get("/admin/queue", follow_redirects=False).status_code == 403
    assert client.get("/api/admin/requests").status_code == 403

    stranger = TestClient(app)
    assert stranger.get("/api/admin/queue").status_code == 401
    assert stranger.get("/admin/queue", follow_redirects=False).status_code == 303
    assert stranger.get("/data/queue.json").status_code == 404

    owner = TestClient(app)
    token = csrf(owner)
    signed = post(owner, "/api/login", {"email": "simon.risman@gmail.com", "password": "owner-password-12"}, token)
    assert signed.status_code == 200
    queue = owner.get("/api/admin/queue")
    assert queue.status_code == 200
    assert queue.json()["legs"][0]["origin"] == "BOS"
    page = owner.get("/admin/queue")
    assert page.status_code == 200
    assert "Scrape queue" in page.text

    index = (client.get("/").text)
    assert "GitHub access" not in index
    assert "token-dialog" not in index
    assert 'id="queue"' not in index


def test_admin_password_comes_from_the_environment_and_is_not_reset(tmp_path):
    client, _mailer, app = make_client(tmp_path)
    token = csrf(client)
    assert post(client, "/api/login", {"email": "simon.risman@gmail.com", "password": "owner-password-12"}, token).status_code == 200
    post(client, "/api/logout", {}, token)
    token = csrf(client)
    post(client, "/api/account/forgot", {"email": "simon.risman@gmail.com"}, token)
    from tests.accounts_support import grab

    reset_token = grab(app.state.mailer.outbox[-1]["text"], "reset")
    assert post(
        client,
        "/api/account/reset",
        {"token": reset_token, "password": "changed-password-1", "confirm": "changed-password-1"},
        token,
    ).status_code == 200

    restarted = create_app(app.state.settings, MemoryMailer())
    again = TestClient(restarted)
    token = csrf(again)
    assert post(again, "/api/login", {"email": "simon.risman@gmail.com", "password": "owner-password-12"}, token).status_code == 401
    assert post(again, "/api/login", {"email": "simon.risman@gmail.com", "password": "changed-password-1"}, token).status_code == 200

    forced = create_app(make_settings(tmp_path, admin_password_reset=True), MemoryMailer())
    # make_settings writes the db path from tmp_path, same file, but also rebuilds Settings.
    # The database_url matches the first app because tmp_path is the same.
    forced_client = TestClient(forced)
    token = csrf(forced_client)
    assert post(
        forced_client,
        "/api/login",
        {"email": "simon.risman@gmail.com", "password": "owner-password-12"},
        token,
    ).status_code == 200


def test_bootstrap_does_nothing_without_a_password(tmp_path):
    _client, _mailer, app = make_client(tmp_path, admin_email="simon.risman@gmail.com", admin_password="")
    stranger = TestClient(app)
    token = csrf(stranger)
    response = post(stranger, "/api/login", {"email": "simon.risman@gmail.com", "password": "owner-password-12"}, token)
    assert response.status_code == 401


def test_production_rejects_a_file_database(monkeypatch):
    monkeypatch.setenv("FLIGHTPRICER_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./data/flightpricer.db")
    monkeypatch.setenv("SESSION_SECRET", "present")
    monkeypatch.setenv("RESEND_API_KEY", "present")
    monkeypatch.setenv("EMAIL_FROM", "present")
    monkeypatch.setenv("APP_BASE_URL", "https://example.test")
    monkeypatch.setenv("SCRAPER_TOKEN", "present")
    with pytest.raises(RuntimeError, match="hosted Postgres") as caught:
        Settings.from_env()
    assert "flightpricer.db" not in str(caught.value)


def test_vercel_requires_production_settings(monkeypatch):
    monkeypatch.delenv("FLIGHTPRICER_ENV", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    for name in ("DATABASE_URL", "SESSION_SECRET", "RESEND_API_KEY", "EMAIL_FROM", "APP_BASE_URL", "SCRAPER_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        Settings.from_env()


def test_production_settings_are_required(monkeypatch):
    monkeypatch.setenv("FLIGHTPRICER_ENV", "production")
    for name in ("DATABASE_URL", "SESSION_SECRET", "RESEND_API_KEY", "EMAIL_FROM", "APP_BASE_URL", "SCRAPER_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    try:
        Settings.from_env()
    except RuntimeError as exc:
        message = str(exc)
    else:
        raise AssertionError("production settings should be required")
    for name in ("DATABASE_URL", "SESSION_SECRET", "RESEND_API_KEY", "EMAIL_FROM", "APP_BASE_URL", "SCRAPER_TOKEN"):
        assert name in message


def test_public_dashboard_files_drop_the_token_panel_and_queue():
    root = __import__("pathlib").Path(__file__).parents[1]
    index = (root / "site" / "index.html").read_text(encoding="utf-8")
    script = (root / "site" / "app.js").read_text(encoding="utf-8")
    helpers = (root / "site" / "config-io.js").read_text(encoding="utf-8")
    pages = (root / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
    assert "GitHub access" not in index
    assert "token-dialog" not in index
    assert 'id="queue"' not in index
    assert "api.github.com" not in script
    assert "flightpricer.githubToken" not in script
    assert "data/queue.json" not in script
    assert "emitYaml" not in helpers
    assert "rm -f site/data/queue.json" in pages


def test_access_request_confirmation_and_duplicate_pending(tmp_path):
    client, mailer, _app = make_client(tmp_path)
    token = csrf(client)
    first = post(
        client,
        "/api/access-requests",
        {"name": "Ada", "email": "ada@example.com", "note": "please"},
        token,
    )
    assert first.status_code == 200
    assert first.json()["status"] == "created"
    assert "Request sent" in first.json()["message"]
    assert len(mailer.outbox) == 1
    second = post(
        client,
        "/api/access-requests",
        {"name": "Ada", "email": "ada@example.com", "note": "again"},
        token,
    )
    assert second.status_code == 200
    assert second.json()["status"] == "pending"
    assert "already received" in second.json()["message"]
    assert len(mailer.outbox) == 1
    page = client.get("/request")
    assert page.status_code == 200
    assert 'id="request-card"' in page.text
    assert "FareWatch" in page.text
    assert "Flight Pricer" not in page.text


def test_emails_are_branded_multipart_without_raw_tokens(tmp_path):
    client, mailer, _app = make_client(tmp_path, app_base_url="https://farewatch.dev")
    token = csrf(client)
    post(client, "/api/access-requests", {"name": "Ada", "email": "ada@example.com", "note": "hello"}, token)
    owner = mailer.outbox[-1]
    assert owner["to"] == "simon.risman@gmail.com"
    assert owner["reply_to"] == "simon.risman@gmail.com"
    assert owner["subject"] == "Ada requested FareWatch access"
    assert "Decision-Token" not in owner["text"]
    assert "Decision-Token" not in owner["html"]
    assert "https://farewatch.dev/decide/" in owner["text"]
    assert 'href="https://farewatch.dev/decide/' in owner["html"]
    assert "FareWatch" in owner["html"]
    assert "<html" in owner["html"]
    decision = grab(owner["text"], "decision")
    assert grab(owner["html"], "decision") == decision
    post(client, "/api/decide", {"token": decision, "action": "approve"}, token)
    setup_mail = mailer.outbox[-1]
    assert setup_mail["to"] == "ada@example.com"
    assert setup_mail["subject"] == "Set up your FareWatch account"
    assert "Setup-Token" not in setup_mail["text"]
    assert "https://farewatch.dev/account/setup?token=" in setup_mail["text"]
    assert "https://farewatch.dev/account/setup?token=" in setup_mail["html"]
    assert "farewatch-tau.vercel.app" not in setup_mail["text"]
    setup = grab(setup_mail["text"], "setup")
    post(
        client,
        "/api/account/setup",
        {"token": setup, "password": "correct horse battery", "confirm": "correct horse battery"},
        token,
    )
    post(client, "/api/logout", {}, token)
    token = csrf(client)
    post(client, "/api/account/forgot", {"email": "ada@example.com"}, token)
    reset_mail = mailer.outbox[-1]
    assert reset_mail["subject"] == "Reset your FareWatch password"
    assert "Reset-Token" not in reset_mail["text"]
    assert "Reset-Token" not in reset_mail["html"]
    assert "https://farewatch.dev/account/reset?token=" in reset_mail["text"]
    assert reset_mail["reply_to"] == "simon.risman@gmail.com"


def test_admin_can_resend_setup_email(tmp_path):
    client, mailer, app = make_client(tmp_path, app_base_url="https://farewatch.dev")
    token = csrf(client)
    post(client, "/api/access-requests", {"name": "Ada", "email": "ada@example.com", "note": ""}, token)
    decision = grab(mailer.outbox[-1]["text"], "decision")
    post(client, "/api/decide", {"token": decision, "action": "approve"}, token)
    first_setup = grab(mailer.outbox[-1]["text"], "setup")
    owner = TestClient(app)
    token = csrf(owner)
    assert post(owner, "/api/login", {"email": "simon.risman@gmail.com", "password": "owner-password-12"}, token).status_code == 200
    rows = owner.get("/api/admin/requests").json()["requests"]
    row = next(item for item in rows if item["email"] == "ada@example.com")
    assert row["needs_setup"] is True
    resend = post(owner, f"/api/admin/requests/{row['id']}/resend", {}, token)
    assert resend.status_code == 200
    second = mailer.outbox[-1]
    assert second["to"] == "ada@example.com"
    assert second["subject"] == "Set up your FareWatch account"
    second_setup = grab(second["text"], "setup")
    assert second_setup != first_setup
    stale = post(
        client,
        "/api/account/setup",
        {"token": first_setup, "password": "correct horse battery", "confirm": "correct horse battery"},
        csrf(client),
    )
    assert stale.status_code == 400
    created = post(
        client,
        "/api/account/setup",
        {"token": second_setup, "password": "correct horse battery", "confirm": "correct horse battery"},
        csrf(client),
    )
    assert created.status_code == 200
    again = post(owner, f"/api/admin/requests/{row['id']}/resend", {}, token)
    assert again.status_code == 409
    rows = owner.get("/api/admin/requests").json()["requests"]
    row = next(item for item in rows if item["email"] == "ada@example.com")
    assert row["needs_setup"] is False
