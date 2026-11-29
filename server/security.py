"""Passwords, session tokens, and rate limits."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from server.db import RateHit, SessionToken, User
from server.errors import ServiceError
from server.settings import Settings


def password_hasher(settings: Settings) -> PasswordHasher:
    return PasswordHasher(
        time_cost=settings.password_time_cost,
        memory_cost=settings.password_memory_cost,
        parallelism=1,
    )


def hash_token(secret: str, token: str) -> str:
    return hmac.new(secret.encode(), token.encode(), hashlib.sha256).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def verify_password(hasher: PasswordHasher, password_hash: str | None, password: str) -> bool:
    if not password_hash:
        return False
    try:
        return hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def check_password_rules(password: object, confirm: object | None = None) -> str:
    if not isinstance(password, str) or len(password) < 10 or len(password) > 200:
        raise ServiceError("Use a password of at least 10 characters.", 400)
    if confirm is not None and password != confirm:
        raise ServiceError("The passwords do not match.", 400)
    return password


def client_ip(request, settings: Settings) -> str:
    if settings.trust_proxy:
        fly = request.headers.get("fly-client-ip")
        if fly:
            return fly.split(",")[0].strip()[:80] or "unknown"
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()[:80] or "unknown"
    client = request.client
    if client is None or not client.host:
        return "unknown"
    return client.host[:80]


def enforce_rate(db: Session, bucket: str, limit: int, window: int, now: datetime) -> None:
    cutoff = now - timedelta(seconds=window)
    count = db.scalar(
        select(func.count()).select_from(RateHit).where(RateHit.bucket == bucket, RateHit.created_at >= cutoff)
    )
    if count is not None and int(count) >= limit:
        raise ServiceError("Too many attempts. Try again later.", 429)
    db.add(RateHit(bucket=bucket[:400], created_at=now))
    db.commit()


def current_user(db: Session, settings: Settings, raw_token: str | None, now: datetime) -> User | None:
    if not raw_token:
        return None
    digest = hash_token(settings.session_secret, raw_token)
    row = db.scalar(select(SessionToken).where(SessionToken.token_hash == digest))
    if row is None or as_utc(row.expires_at) <= now:
        return None
    return db.get(User, row.user_id)


def start_session(db: Session, settings: Settings, user: User, now: datetime) -> str:
    raw = new_token()
    db.add(
        SessionToken(
            id=secrets.token_hex(16),
            token_hash=hash_token(settings.session_secret, raw),
            user_id=user.id,
            expires_at=now + timedelta(seconds=settings.session_ttl),
            created_at=now,
        )
    )
    db.commit()
    return raw


def clear_sessions(db: Session, user_id: str) -> None:
    db.execute(delete(SessionToken).where(SessionToken.user_id == user_id))


def end_session(db: Session, settings: Settings, raw_token: str | None) -> None:
    if not raw_token:
        return
    digest = hash_token(settings.session_secret, raw_token)
    db.execute(delete(SessionToken).where(SessionToken.token_hash == digest))
    db.commit()
