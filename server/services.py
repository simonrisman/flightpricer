"""Invite-only accounts, personal routes, and deduped scrape jobs."""

from __future__ import annotations

import json
import logging
import re
import secrets
import time
from datetime import date, datetime, timedelta, timezone

import httpx
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from scraper.config import AppConfig, ConfigError, load_config
from scraper.coverage import DestinationPlan, plan_destination, reused_searches
from server.db import AccessRequest, ResetToken, ScrapeJob, User, Watch, WatchDest
from server.errors import ServiceError
from server.mail import EmailMessage, Mailer, branded_email
from server.security import (
    as_utc,
    check_password_rules,
    clear_sessions,
    enforce_rate,
    hash_token,
    new_token,
    start_session,
    verify_password,
)
from server.settings import Settings

logger = logging.getLogger("flightpricer.accounts")

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
AIRPORT = re.compile(r"^[A-Z]{3}$")
MAX_DESTINATIONS = 5
MAX_WINDOW_DAYS = 31
RESULT_KEYS = {
    "key",
    "route_id",
    "origin",
    "dest",
    "depart",
    "return",
    "price",
    "airline",
    "stops",
    "duration",
    "depart_time",
    "arrive_time",
    "google_url",
    "fetched_at",
    "stale",
    "error",
    "prev_price",
    "delta",
    "best_ever",
    "best_ever_date",
}
MAIN_ORIGINS = ("BOS", "JFK", "EWR")
STALE_CLAIM = timedelta(hours=3)
REFRESH_AFTER = timedelta(hours=20)
MAX_ATTEMPTS = 3
# One personal run can drain a small invite-only queue. Pending jobs sort
# ahead of refreshes, so a full batch still picks up new watches first.
CLAIM_CAP = 20


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return as_utc(value).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def user_payload(user: User | None) -> dict | None:
    if user is None:
        return None
    return {"id": user.id, "email": user.email, "name": user.name, "role": user.role}


def normalize_email(value: object) -> str:
    text = str(value or "").strip().lower()
    if not EMAIL.fullmatch(text) or len(text) > 320:
        raise ServiceError("Enter a valid email address.", 400)
    return text


def normalize_name(value: object) -> str:
    text = " ".join(str(value or "").split())
    if not text or len(text) > 200:
        raise ServiceError("Enter your name.", 400)
    return text


def normalize_note(value: object) -> str:
    text = str(value or "").strip()
    if len(text) > 2000:
        raise ServiceError("The note is too long.", 400)
    return text


def normalize_airport(value: object, label: str) -> str:
    code = str(value or "").strip().upper()
    if not AIRPORT.fullmatch(code):
        raise ServiceError(f"{label} must be a 3-letter airport code.", 400)
    return code


def parse_date(value: object, label: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise ServiceError(f"{label} must be YYYY-MM-DD.", 400) from exc


def check_window(start: date, end: date) -> None:
    if end < start:
        raise ServiceError("The window start is after the end.", 400)
    if (end - start).days + 1 > MAX_WINDOW_DAYS:
        raise ServiceError("Each destination window can be at most 31 days.", 400)


def load_main_config(settings: Settings) -> AppConfig:
    try:
        return load_config(settings.config_path)
    except ConfigError as exc:
        raise ServiceError("The main route list could not be read.", 500) from exc


def load_document(settings: Settings, cache: dict, name: str, filename: str, url: str) -> dict:
    now = time.time()
    cached = cache.get(name)
    if url and cached and now - cached[0] < 300:
        return cached[1]
    if url:
        try:
            response = httpx.get(url, timeout=30, follow_redirects=True)
            response.raise_for_status()
            data = response.json()
            if isinstance(data, dict):
                cache[name] = (now, data)
                return data
        except Exception:
            logger.warning("could not fetch %s", name)
            if cached:
                return cached[1]
    path = settings.data_dir / filename
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def bootstrap_admin(db: Session, settings: Settings, hasher) -> None:
    email = settings.admin_email.strip().lower()
    password = settings.admin_password
    if not email or not password:
        if email and not password:
            logger.warning("ADMIN_EMAIL is set but ADMIN_PASSWORD is empty; the admin account was not created")
        return
    if len(password) < 10:
        raise RuntimeError("ADMIN_PASSWORD must be at least 10 characters.")
    user = db.scalar(select(User).where(User.email == email))
    now = datetime.now(timezone.utc)
    if user is None:
        db.add(
            User(
                id=secrets.token_hex(16),
                email=email,
                name=settings.admin_name,
                password_hash=hasher.hash(password),
                role="admin",
                created_at=now,
            )
        )
        db.commit()
        logger.info("admin account created")
        return
    user.role = "admin"
    if settings.admin_password_reset or not user.password_hash:
        user.password_hash = hasher.hash(password)
        clear_sessions(db, user.id)
        logger.info("admin password set")
    db.commit()
    logger.info("admin account is ready")


def _compose_email(
    settings: Settings,
    *,
    to: str,
    subject: str,
    heading: str,
    body: str,
    footer: str,
    button_label: str | None = None,
    button_url: str | None = None,
    preview: str = "",
) -> EmailMessage:
    text, html = branded_email(
        preview=preview or heading,
        heading=heading,
        body=body,
        button_label=button_label,
        button_url=button_url,
        footer=footer,
    )
    return EmailMessage(
        to=to,
        subject=subject,
        text=text,
        html=html,
        reply_to=settings.owner_email,
    )


def _send(mailer: Mailer, message: EmailMessage) -> None:
    try:
        mailer.send(message)
    except Exception as exc:
        logger.error("email send failed")
        raise ServiceError("The email could not be sent. Try again later.", 503) from exc


def request_access(
    db: Session,
    settings: Settings,
    mailer: Mailer,
    *,
    name: object,
    email: object,
    note: object,
    ip: str,
    now: datetime,
) -> str:
    enforce_rate(db, f"request:ip:{ip}", settings.request_ip_limit, settings.request_ip_window, now)
    clean_name = normalize_name(name)
    clean_email = normalize_email(email)
    clean_note = normalize_note(note)
    enforce_rate(
        db,
        f"request:email:{clean_email}",
        settings.request_email_limit,
        settings.request_email_window,
        now,
    )
    pending = db.scalar(
        select(AccessRequest).where(AccessRequest.email == clean_email, AccessRequest.status == "pending")
    )
    if pending is not None:
        return "pending"
    token = new_token()
    row = AccessRequest(
        id=secrets.token_hex(16),
        name=clean_name,
        email=clean_email,
        note=clean_note,
        status="pending",
        created_at=now,
        decision_token_hash=hash_token(settings.session_secret, token),
        decision_expires_at=now + timedelta(seconds=settings.decision_ttl),
    )
    db.add(row)
    db.commit()
    review = f"{settings.app_base_url}/decide/{token}"
    admin = f"{settings.app_base_url}/admin/requests"
    note_block = clean_note or "(none)"
    try:
        _send(
            mailer,
            _compose_email(
                settings,
                to=settings.owner_email,
                subject=f"{clean_name} requested FareWatch access",
                heading="New access request",
                body=f"{clean_name} ({clean_email}) asked for a FareWatch account.\n\nNote:\n{note_block}\n\nYou can also review requests while signed in:\n{admin}",
                button_label="Review request",
                button_url=review,
                footer="You received this because you are the FareWatch owner.",
                preview=f"{clean_name} requested FareWatch access",
            ),
        )
    except ServiceError:
        db.delete(row)
        db.commit()
        raise
    return "created"


def _pending_by_decision_token(db: Session, settings: Settings, token: str, now: datetime) -> AccessRequest:
    digest = hash_token(settings.session_secret, token)
    row = db.scalar(select(AccessRequest).where(AccessRequest.decision_token_hash == digest))
    if row is None or row.status != "pending" or row.decision_expires_at is None:
        raise ServiceError("This link is invalid or already used.", 400)
    if as_utc(row.decision_expires_at) <= now:
        raise ServiceError("This link is invalid or already used.", 400)
    return row


def describe_decision(db: Session, settings: Settings, token: str, now: datetime) -> AccessRequest:
    return _pending_by_decision_token(db, settings, token, now)


def _finish_approval(db: Session, settings: Settings, mailer: Mailer, row: AccessRequest, now: datetime) -> None:
    existing = db.scalar(select(User).where(User.email == row.email))
    if existing is not None and existing.password_hash:
        row.status = "approved"
        row.decided_at = now
        row.decision_token_hash = None
        _send(mailer, _account_ready_email(settings, row.email))
        db.commit()
        return
    _issue_setup_email(db, settings, mailer, row, now, mark_approved=True)


def _account_ready_email(settings: Settings, email: str) -> EmailMessage:
    login = f"{settings.app_base_url}/login"
    return _compose_email(
        settings,
        to=email,
        subject="Your FareWatch account is ready",
        heading="Your FareWatch account is ready",
        body="You already have a FareWatch account. Sign in with your existing password, or reset it if you need to.",
        button_label="Sign in",
        button_url=login,
        footer="You received this because a FareWatch access request for this email was approved.",
    )


def _issue_setup_email(
    db: Session,
    settings: Settings,
    mailer: Mailer,
    row: AccessRequest,
    now: datetime,
    *,
    mark_approved: bool,
) -> None:
    setup = new_token()
    row.setup_token_hash = hash_token(settings.session_secret, setup)
    row.setup_expires_at = now + timedelta(seconds=settings.setup_ttl)
    link = f"{settings.app_base_url}/account/setup?token={setup}"
    _send(
        mailer,
        _compose_email(
            settings,
            to=row.email,
            subject="Set up your FareWatch account",
            heading="Set up your FareWatch account",
            body="Your FareWatch access request was approved. Set a password with this one-time link. It expires in 7 days.",
            button_label="Set your password",
            button_url=link,
            footer="You received this because your FareWatch access request was approved. If you did not request access, you can ignore this email.",
        ),
    )
    if mark_approved:
        row.status = "approved"
        row.decided_at = now
        row.decision_token_hash = None
    db.commit()


def resend_setup_email(db: Session, settings: Settings, mailer: Mailer, request_id: str, now: datetime) -> None:
    row = db.get(AccessRequest, request_id)
    if row is None:
        raise ServiceError("Request not found.", 404)
    if row.status != "approved":
        raise ServiceError("Only approved requests can be sent a setup email.", 409)
    existing = db.scalar(select(User).where(User.email == row.email))
    if existing is not None and existing.password_hash:
        raise ServiceError("This account is already set up.", 409)
    _issue_setup_email(db, settings, mailer, row, now, mark_approved=False)


def decide_with_token(
    db: Session,
    settings: Settings,
    mailer: Mailer,
    *,
    token: str,
    action: str,
    ip: str,
    now: datetime,
) -> str:
    enforce_rate(db, f"decide:ip:{ip}", settings.token_attempt_limit, settings.token_attempt_window, now)
    if action not in {"approve", "deny"}:
        raise ServiceError("Choose approve or deny.", 400)
    row = _pending_by_decision_token(db, settings, token, now)
    if action == "deny":
        _deny(db, mailer, settings, row, now)
        return "denied"
    _finish_approval(db, settings, mailer, row, now)
    return "approved"


def _require_pending(db: Session, request_id: str) -> AccessRequest:
    row = db.get(AccessRequest, request_id)
    if row is None:
        raise ServiceError("Request not found.", 404)
    if row.status != "pending":
        raise ServiceError("This request was already decided.", 409)
    return row


def approve_request(db: Session, settings: Settings, mailer: Mailer, request_id: str, now: datetime) -> None:
    row = _require_pending(db, request_id)
    _finish_approval(db, settings, mailer, row, now)


def deny_request(db: Session, settings: Settings, mailer: Mailer, request_id: str, now: datetime) -> None:
    row = _require_pending(db, request_id)
    _deny(db, mailer, settings, row, now)


def _deny(db: Session, mailer: Mailer, settings: Settings, row: AccessRequest, now: datetime) -> None:
    row.status = "denied"
    row.decided_at = now
    row.decision_token_hash = None
    row.setup_token_hash = None
    db.commit()
    try:
        mailer.send(
            _compose_email(
                settings,
                to=row.email,
                subject="Update on your FareWatch access request",
                heading="Update on your FareWatch access request",
                body="Your FareWatch access request was not approved. If you think this is a mistake, reply to this email.",
                footer="You received this because you requested FareWatch access.",
            )
        )
    except Exception:
        logger.error("denial email failed")


def list_requests(db: Session) -> list[dict]:
    rows = db.scalars(select(AccessRequest).order_by(AccessRequest.created_at.desc()).limit(50)).all()
    emails = {row.email for row in rows}
    users = {}
    if emails:
        users = {user.email: user for user in db.scalars(select(User).where(User.email.in_(emails))).all()}
    result = []
    for row in rows:
        user = users.get(row.email)
        needs_setup = row.status == "approved" and (user is None or not user.password_hash)
        result.append(
            {
                "id": row.id,
                "name": row.name,
                "email": row.email,
                "note": row.note,
                "status": row.status,
                "created_at": iso(row.created_at),
                "decided_at": iso(row.decided_at),
                "needs_setup": needs_setup,
            }
        )
    return result


def setup_account(
    db: Session,
    settings: Settings,
    hasher,
    *,
    token: str,
    password: object,
    confirm: object,
    ip: str,
    now: datetime,
) -> tuple[User, str]:
    enforce_rate(db, f"setup:ip:{ip}", settings.token_attempt_limit, settings.token_attempt_window, now)
    clean = check_password_rules(password, confirm)
    digest = hash_token(settings.session_secret, token or "")
    row = db.scalar(select(AccessRequest).where(AccessRequest.setup_token_hash == digest))
    if (
        row is None
        or row.status != "approved"
        or row.setup_expires_at is None
        or as_utc(row.setup_expires_at) <= now
    ):
        raise ServiceError("This setup link is invalid or expired.", 400)
    user = db.scalar(select(User).where(User.email == row.email))
    if user is not None and user.password_hash:
        raise ServiceError("This account already has a password. Sign in or reset it.", 400)
    if user is None:
        user = User(
            id=secrets.token_hex(16),
            email=row.email,
            name=row.name,
            password_hash=None,
            role="user",
            created_at=now,
        )
        db.add(user)
    user.password_hash = hasher.hash(clean)
    user.name = row.name
    row.setup_token_hash = None
    clear_sessions(db, user.id)
    db.commit()
    raw = start_session(db, settings, user, now)
    return user, raw


def login(
    db: Session,
    settings: Settings,
    hasher,
    dummy_hash: str,
    *,
    email: object,
    password: object,
    ip: str,
    now: datetime,
) -> tuple[User, str]:
    enforce_rate(db, f"login:ip:{ip}", settings.login_limit, settings.login_window, now)
    clean_email = str(email or "").strip().lower()
    enforce_rate(db, f"login:email:{clean_email}", settings.login_limit, settings.login_window, now)
    user = db.scalar(select(User).where(User.email == clean_email)) if clean_email else None
    supplied = password if isinstance(password, str) else ""
    if user is None or not user.password_hash:
        verify_password(hasher, dummy_hash, supplied)
        raise ServiceError("Email or password is wrong.", 401)
    if not verify_password(hasher, user.password_hash, supplied):
        raise ServiceError("Email or password is wrong.", 401)
    return user, start_session(db, settings, user, now)


def forgot_password(
    db: Session,
    settings: Settings,
    mailer: Mailer,
    hasher,
    *,
    email: object,
    ip: str,
    now: datetime,
) -> None:
    enforce_rate(db, f"reset:ip:{ip}", settings.reset_limit, settings.reset_window, now)
    clean_email = str(email or "").strip().lower()
    if clean_email:
        enforce_rate(db, f"reset:email:{clean_email}", settings.reset_limit, settings.reset_window, now)
    user = db.scalar(select(User).where(User.email == clean_email)) if EMAIL.fullmatch(clean_email or "") else None
    if user is None or not user.password_hash:
        return
    token = new_token()
    reset = ResetToken(
        id=secrets.token_hex(16),
        user_id=user.id,
        token_hash=hash_token(settings.session_secret, token),
        expires_at=now + timedelta(seconds=settings.reset_ttl),
        used_at=None,
    )
    db.add(reset)
    db.commit()
    link = f"{settings.app_base_url}/account/reset?token={token}"
    try:
        _send(
            mailer,
            _compose_email(
                settings,
                to=user.email,
                subject="Reset your FareWatch password",
                heading="Reset your FareWatch password",
                body="Use this one-time link to choose a new password. It expires in 1 hour.",
                button_label="Reset password",
                button_url=link,
                footer="You received this because a password reset was requested for this FareWatch account. If you did not ask for this, you can ignore the email.",
            ),
        )
    except ServiceError:
        db.delete(reset)
        db.commit()
        raise


def reset_password(
    db: Session,
    settings: Settings,
    hasher,
    *,
    token: str,
    password: object,
    confirm: object,
    ip: str,
    now: datetime,
) -> tuple[User, str]:
    enforce_rate(db, f"reset-use:ip:{ip}", settings.token_attempt_limit, settings.token_attempt_window, now)
    clean = check_password_rules(password, confirm)
    digest = hash_token(settings.session_secret, token or "")
    row = db.scalar(select(ResetToken).where(ResetToken.token_hash == digest))
    if row is None or row.used_at is not None or as_utc(row.expires_at) <= now:
        raise ServiceError("This reset link is invalid or expired.", 400)
    user = db.get(User, row.user_id)
    if user is None:
        raise ServiceError("This reset link is invalid or expired.", 400)
    user.password_hash = hasher.hash(clean)
    row.used_at = now
    clear_sessions(db, user.id)
    db.commit()
    return user, start_session(db, settings, user, now)


def _lengths(plan: DestinationPlan) -> str:
    return ",".join(str(length) for length in plan.trip_length_days)


def _parse_lengths(value: str) -> list[int]:
    lengths: list[int] = []
    for part in value.split(","):
        if not part:
            continue
        lengths.append(int(part))
    return lengths


def save_routes(db: Session, settings: Settings, user: User, payload: dict, now: datetime) -> dict:
    if not isinstance(payload, dict):
        raise ServiceError("Send a JSON object.", 400)
    origin_value = payload.get("origin")
    if isinstance(origin_value, list):
        raise ServiceError("Choose exactly one origin airport.", 400)
    origin = normalize_airport(origin_value, "Origin")
    raw_destinations = payload.get("destinations", [])
    if not isinstance(raw_destinations, list):
        raise ServiceError("destinations must be a list.", 400)
    if len(raw_destinations) > MAX_DESTINATIONS:
        raise ServiceError("A personal page can have at most 5 destinations.", 400)
    config = load_main_config(settings)
    cleaned: list[tuple[str, date, date, DestinationPlan]] = []
    seen: set[str] = set()
    for item in raw_destinations:
        if not isinstance(item, dict):
            raise ServiceError("Each destination needs a code and a date window.", 400)
        dest = normalize_airport(item.get("dest"), "Destination")
        if dest in seen:
            raise ServiceError("Destinations must be unique.", 400)
        seen.add(dest)
        start = parse_date(item.get("start"), "Window start")
        end = parse_date(item.get("end"), "Window end")
        check_window(start, end)
        cleaned.append((dest, start, end, plan_destination(config, origin, dest, start, end)))
    watch = db.get(Watch, user.id)
    if watch is None:
        watch = Watch(user_id=user.id, origin=origin, updated_at=now)
        db.add(watch)
    else:
        watch.origin = origin
        watch.updated_at = now
    db.execute(delete(WatchDest).where(WatchDest.user_id == user.id))
    for position, (dest, start, end, _plan) in enumerate(cleaned):
        db.add(
            WatchDest(
                id=secrets.token_hex(16),
                user_id=user.id,
                position=position,
                dest=dest,
                window_start=start,
                window_end=end,
            )
        )
    for dest, start, end, plan in cleaned:
        for segment in plan.uncovered:
            fingerprint = plan.fingerprint(origin, segment)
            existing = db.scalar(select(ScrapeJob).where(ScrapeJob.fingerprint == fingerprint))
            if existing is not None:
                continue
            db.add(
                ScrapeJob(
                    id=secrets.token_hex(16),
                    fingerprint=fingerprint,
                    origin=origin,
                    dest=dest,
                    window_start=segment.start,
                    window_end=segment.end,
                    trip_lengths=_lengths(plan),
                    label=plan.label,
                    status="pending",
                    attempts=0,
                    error=None,
                    results_json="[]",
                    created_at=now,
                    claimed_at=None,
                    finished_at=None,
                )
            )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ServiceError("Could not save those routes. Try again.", 409) from None
    latest = load_document(settings, {}, "latest", "latest.json", _latest_url(settings))
    return _view(db, user, config, latest)


def _latest_url(settings: Settings) -> str:
    if not settings.public_data_url:
        return ""
    return settings.public_data_url + "/data/latest.json"


def view_routes(db: Session, settings: Settings, user: User, cache: dict) -> dict:
    config = load_main_config(settings)
    latest = load_document(settings, cache, "latest", "latest.json", _latest_url(settings))
    return _view(db, user, config, latest)


def _view(db: Session, user: User, config: AppConfig, latest: dict) -> dict:
    watch = db.get(Watch, user.id)
    if watch is None:
        return {"origin": "", "destinations": []}
    destinations = db.scalars(
        select(WatchDest).where(WatchDest.user_id == user.id).order_by(WatchDest.position)
    ).all()
    payload = []
    for item in destinations:
        plan = plan_destination(config, watch.origin, item.dest, item.window_start, item.window_end)
        searches = reused_searches(latest, watch.origin, item.dest, plan.covered)
        for row in searches:
            row["source"] = "main"
        jobs = []
        for segment in plan.uncovered:
            fingerprint = plan.fingerprint(watch.origin, segment)
            job = db.scalar(select(ScrapeJob).where(ScrapeJob.fingerprint == fingerprint))
            jobs.append(
                {
                    "start": segment.start.isoformat(),
                    "end": segment.end.isoformat(),
                    "status": job.status if job is not None else "pending",
                    "error": job.error if job is not None else None,
                }
            )
            if job is None or not job.results_json:
                continue
            try:
                stored = json.loads(job.results_json)
            except json.JSONDecodeError:
                stored = []
            known = {row.get("key") for row in searches}
            for row in stored if isinstance(stored, list) else []:
                if not isinstance(row, dict) or row.get("key") in known:
                    continue
                if not isinstance(row.get("price"), int):
                    continue
                try:
                    depart = date.fromisoformat(str(row.get("depart")))
                except ValueError:
                    continue
                if segment.start <= depart <= segment.end and row.get("origin") == watch.origin and row.get("dest") == item.dest:
                    copied = dict(row)
                    copied["source"] = "personal"
                    searches.append(copied)
                    known.add(copied.get("key"))
        searches.sort(key=lambda row: (row.get("price", 0), row.get("depart") or ""))
        priced = [row for row in searches if isinstance(row.get("price"), int)]
        cheapest = None
        if priced:
            winner = min(priced, key=lambda row: (row["price"], row.get("depart") or "", row.get("origin") or ""))
            cheapest = {
                "key": winner.get("key"),
                "price": winner["price"],
                "depart": winner.get("depart"),
                "return": winner.get("return"),
                "origin": winner.get("origin"),
                "dest": winner.get("dest"),
                "fetched_at": winner.get("fetched_at"),
            }
        payload.append(
            {
                "dest": item.dest,
                "label": plan.label,
                "start": item.window_start.isoformat(),
                "end": item.window_end.isoformat(),
                "trip_length_days": list(plan.trip_length_days),
                "covered": [{"start": segment.start.isoformat(), "end": segment.end.isoformat()} for segment in plan.covered],
                "uncovered": jobs,
                "cheapest": cheapest,
                "searches": searches,
            }
        )
    return {"origin": watch.origin, "destinations": payload}


def _job_spec(job: ScrapeJob) -> dict:
    return {
        "id": job.id,
        "origin": job.origin,
        "dest": job.dest,
        "label": job.label or job.dest,
        "window_start": job.window_start.isoformat(),
        "window_end": job.window_end.isoformat(),
        "trip_length_days": _parse_lengths(job.trip_lengths),
    }


def claim_jobs(
    db: Session,
    origin: str,
    limit: int,
    now: datetime,
    exclude: set[str] | None = None,
) -> list[dict]:
    code = origin.strip().upper()
    if code == "ALL":
        rows = db.scalars(select(ScrapeJob)).all()
    elif code == "OTHER":
        rows = db.scalars(select(ScrapeJob).where(ScrapeJob.origin.notin_(MAIN_ORIGINS))).all()
    elif AIRPORT.fullmatch(code):
        rows = db.scalars(select(ScrapeJob).where(ScrapeJob.origin == code)).all()
    else:
        raise ServiceError("origin must be an airport code, ALL, or OTHER.", 400)
    skipped = exclude or set()
    eligible: list[tuple[int, datetime, ScrapeJob]] = []
    for job in rows:
        if job.id in skipped:
            continue
        if job.status == "running" and job.claimed_at and as_utc(job.claimed_at) <= now - STALE_CLAIM:
            if job.attempts >= MAX_ATTEMPTS:
                job.status = "failed"
                job.error = job.error or "The scrape did not finish."
                job.finished_at = now
                continue
        take = False
        rank = 1
        if job.status == "pending":
            take = True
            rank = 0
        elif job.status == "running" and job.claimed_at and as_utc(job.claimed_at) <= now - STALE_CLAIM:
            take = True
            rank = 0
        elif job.status == "failed" and job.attempts < MAX_ATTEMPTS:
            take = True
            rank = 0
        elif job.status == "done" and job.finished_at and as_utc(job.finished_at) <= now - REFRESH_AFTER:
            take = True
            rank = 1
        if take:
            eligible.append((rank, job.created_at, job))
    eligible.sort(key=lambda item: (item[0], as_utc(item[1])))
    chosen = [job for _rank, _created, job in eligible[: max(1, min(limit, CLAIM_CAP))]]
    for job in chosen:
        job.status = "running"
        job.claimed_at = now
        job.attempts += 1
    db.commit()
    return [_job_spec(job) for job in chosen]


def _clean_results(searches: object) -> list[dict]:
    if not isinstance(searches, list):
        raise ServiceError("searches must be a list.", 400)
    if len(searches) > 2000:
        raise ServiceError("Too many results.", 400)
    cleaned: list[dict] = []
    for item in searches:
        if not isinstance(item, dict):
            continue
        cleaned.append({key: item.get(key) for key in RESULT_KEYS if key in item})
    return cleaned


def complete_job(db: Session, job_id: str, searches: object, now: datetime) -> None:
    job = db.get(ScrapeJob, job_id)
    if job is None:
        raise ServiceError("Job not found.", 404)
    job.results_json = json.dumps(_clean_results(searches))
    job.status = "done"
    job.error = None
    job.finished_at = now
    job.attempts = 0
    db.commit()


def fail_job(db: Session, job_id: str, error: str, now: datetime) -> None:
    job = db.get(ScrapeJob, job_id)
    if job is None:
        raise ServiceError("Job not found.", 404)
    job.error = (error or "scrape failed")[:500]
    job.finished_at = now
    job.status = "failed" if job.attempts >= MAX_ATTEMPTS else "pending"
    db.commit()
