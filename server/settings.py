"""Runtime settings. Secrets come from the environment, never from the repo."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    database_url: str
    session_secret: str
    data_dir: Path
    config_path: Path
    site_dir: Path
    app_base_url: str
    owner_email: str
    admin_email: str
    admin_password: str
    admin_name: str
    admin_password_reset: bool
    resend_api_key: str
    email_from: str
    email_backend: str
    scraper_token: str
    public_data_url: str
    queue_source_url: str
    cookie_secure: bool
    trust_proxy: bool
    environment: str = "development"
    login_limit: int = 8
    login_window: int = 15 * 60
    request_ip_limit: int = 5
    request_ip_window: int = 60 * 60
    request_email_limit: int = 3
    request_email_window: int = 24 * 60 * 60
    reset_limit: int = 5
    reset_window: int = 60 * 60
    token_attempt_limit: int = 20
    token_attempt_window: int = 60 * 60
    decision_ttl: int = 7 * 24 * 3600
    setup_ttl: int = 7 * 24 * 3600
    reset_ttl: int = 60 * 60
    session_ttl: int = 14 * 24 * 3600
    password_time_cost: int = 3
    password_memory_cost: int = 65536
    github_repo: str = "simonrisman/flightpricer"

    @classmethod
    def from_env(cls) -> Settings:
        raw_env = os.environ.get("FLIGHTPRICER_ENV", "").strip().lower()
        if raw_env:
            environment = raw_env
        elif os.environ.get("VERCEL"):
            environment = "production"
        else:
            environment = "development"
        production = environment == "production"
        database_url = os.environ.get("DATABASE_URL", "").strip()
        session_secret = os.environ.get("SESSION_SECRET", "").strip()
        resend_key = os.environ.get("RESEND_API_KEY", "").strip()
        email_from = os.environ.get("EMAIL_FROM", "").strip()
        app_base_url = os.environ.get("APP_BASE_URL", "http://127.0.0.1:8000").strip().rstrip("/")
        scraper_token = os.environ.get("SCRAPER_TOKEN", "").strip()
        github_repo = os.environ.get("GITHUB_REPO", "simonrisman/flightpricer").strip()
        if production:
            missing = [
                name
                for name, value in (
                    ("DATABASE_URL", database_url),
                    ("SESSION_SECRET", session_secret),
                    ("RESEND_API_KEY", resend_key),
                    ("EMAIL_FROM", email_from),
                    ("APP_BASE_URL", os.environ.get("APP_BASE_URL", "").strip()),
                    ("SCRAPER_TOKEN", scraper_token),
                )
                if not value
            ]
            if missing:
                raise RuntimeError("Missing production settings: " + ", ".join(missing))
            if database_url.startswith("sqlite"):
                raise RuntimeError("DATABASE_URL must be a hosted Postgres URL in production.")
        else:
            if not session_secret:
                raise RuntimeError("Set SESSION_SECRET. For local use, any long random string is enough.")
            if not database_url:
                database_url = "sqlite:///./data/flightpricer.db"
        if resend_key:
            backend = "resend"
        elif production:
            backend = "resend"
        else:
            backend = os.environ.get("EMAIL_BACKEND", "console").strip().lower() or "console"
        public_data_url = os.environ.get("PUBLIC_DATA_URL", "").strip().rstrip("/")
        if not public_data_url and production:
            public_data_url = "https://simonrisman.github.io/flightpricer"
        queue_source_url = os.environ.get("QUEUE_SOURCE_URL", "").strip()
        if not queue_source_url and production:
            queue_source_url = f"https://raw.githubusercontent.com/{github_repo}/main/site/data/queue.json"
        secure_default = app_base_url.startswith("https://")
        return cls(
            database_url=normalize_database_url(database_url),
            session_secret=session_secret,
            data_dir=Path(os.environ.get("DATA_DIR", "site/data")),
            config_path=Path(os.environ.get("CONFIG_PATH", "config.yaml")),
            site_dir=Path(os.environ.get("SITE_DIR", "site")),
            app_base_url=app_base_url,
            owner_email=os.environ.get("OWNER_EMAIL", "simon.risman@gmail.com").strip().lower(),
            admin_email=os.environ.get("ADMIN_EMAIL", "").strip().lower(),
            admin_password=os.environ.get("ADMIN_PASSWORD", ""),
            admin_name=os.environ.get("ADMIN_NAME", "Simon Risman").strip() or "Simon Risman",
            admin_password_reset=_flag("ADMIN_PASSWORD_RESET", False),
            resend_api_key=resend_key,
            email_from=email_from,
            email_backend=backend,
            scraper_token=scraper_token,
            public_data_url=public_data_url,
            queue_source_url=queue_source_url,
            cookie_secure=_flag("COOKIE_SECURE", secure_default),
            trust_proxy=_flag("TRUST_PROXY", production),
            environment=environment,
            github_repo=github_repo,
        )
