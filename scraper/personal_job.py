"""Claim and scrape personal fare windows with the same price pass as the main list.

GitHub Actions calls this several times a day. Each run claims pending jobs for
every origin (and refreshes jobs the server marks due), then uses
scraper.main --price-pass, which already applies the delay, throttle backoff,
and failed-date cooldown.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import tempfile
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path

import httpx
import yaml

from scraper.config import AppConfig, load_config
from scraper.expand import expand_routes
from scraper.main import run
from scraper.models import Search


def config_for_job(job: dict, base: AppConfig) -> AppConfig:
    payload = {
        "settings": base.settings.model_dump(mode="json"),
        "routes": [
            {
                "id": "personal",
                "label": job.get("label") or job["dest"],
                "origins": [job["origin"]],
                "destinations": [job["dest"]],
                "trip": "round_trip",
                "depart_window": {"start": job["window_start"], "end": job["window_end"]},
                "trip_length_days": list(job["trip_length_days"]),
                "active": True,
            }
        ],
    }
    return AppConfig.model_validate(payload)


def searches_for_job(job: dict, base: AppConfig, today: date) -> list[Search]:
    return expand_routes(config_for_job(job, base).routes, today)


def write_job_config(job: dict, base: AppConfig, path: Path) -> None:
    payload = config_for_job(job, base).model_dump(mode="json")
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


def result_rows(latest: dict) -> list[dict]:
    rows: list[dict] = []
    for route in latest.get("routes") or []:
        if not isinstance(route, dict):
            continue
        for search in route.get("searches") or []:
            if isinstance(search, dict) and isinstance(search.get("price"), int):
                rows.append(search)
    return rows


# Matches server.services.CLAIM_CAP. One run drains the queue up to this many
# jobs; the next scheduled run picks up anything still waiting.
CLAIM_LIMIT = 20
FALLBACK_ORIGINS = ("BOS", "JFK", "EWR", "OTHER")


@contextmanager
def _quiet():
    """Hide scrape logs. Personal windows and fares must not reach public Actions logs."""
    buffer = io.StringIO()
    with redirect_stdout(buffer), redirect_stderr(buffer):
        yield buffer


def execute_job(job: dict, base: AppConfig, today: date | None = None) -> list[dict]:
    when = today or date.today()
    if not searches_for_job(job, base, when):
        return []
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        config_path = root / "config.yaml"
        data_dir = root / "data"
        data_dir.mkdir()
        write_job_config(job, base, config_path)
        argv = ["--price-pass", "--config", str(config_path), "--data-dir", str(data_dir)]
        if today is not None:
            argv.extend(["--today", today.isoformat()])
        with _quiet() as captured:
            code = run(argv)
        latest_path = data_dir / "latest.json"
        latest = json.loads(latest_path.read_text(encoding="utf-8")) if latest_path.exists() else {}
        rows = result_rows(latest)
        if code != 0 and not rows:
            detail = captured.getvalue().strip()
            tail = detail[-400:] if detail else f"exit {code}"
            raise RuntimeError(tail)
        return rows


def _claim(client, origin: str, exclude: list[str]):
    response = client.post(
        "/api/internal/jobs/claim",
        json={"origin": origin, "limit": CLAIM_LIMIT, "exclude": exclude},
    )
    status = getattr(response, "status_code", 200)
    if status == 400 and origin == "ALL":
        return None
    response.raise_for_status()
    body = response.json()
    jobs = body.get("jobs") if isinstance(body, dict) else None
    return list(jobs or [])


def _fail(client, job_id: str, message: str) -> None:
    try:
        client.post(f"/api/internal/jobs/{job_id}/fail", json={"error": message[:500] or "scrape failed"})
    except Exception:
        print("could not report the failure", flush=True)


def _scrape_one(client, job: dict, base: AppConfig) -> int:
    print("personal job started", flush=True)
    try:
        rows = execute_job(job, base)
        done = client.post(f"/api/internal/jobs/{job['id']}/complete", json={"searches": rows})
        done.raise_for_status()
        print(f"personal job saved {len(rows)}", flush=True)
        return 0
    except Exception as exc:
        print("personal job failed", flush=True)
        message = " ".join(str(exc).split()) or "scrape failed"
        _fail(client, str(job["id"]), message)
        return 1


def _drain(client, origin: str, seen: set[str], base: AppConfig) -> tuple[int, bool] | None:
    """Scrape claimable jobs for one origin. None means this server has no ALL claim."""
    worst = 0
    claimed_any = False
    while len(seen) < CLAIM_LIMIT:
        jobs = _claim(client, origin, sorted(seen))
        if jobs is None:
            return None
        fresh = []
        repeated = False
        for job in jobs:
            job_id = str(job.get("id") or "")
            if not job_id or job_id in seen:
                repeated = True
                continue
            fresh.append(job)
        if repeated:
            for job in jobs:
                job_id = str(job.get("id") or "")
                if job_id and job_id in seen:
                    _fail(client, job_id, "scrape failed")
        if not fresh:
            break
        for job in fresh:
            if len(seen) >= CLAIM_LIMIT:
                break
            seen.add(str(job["id"]))
            claimed_any = True
            worst = max(worst, _scrape_one(client, job, base))
        if repeated:
            break
    return worst, claimed_any


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Claim and scrape personal flight windows.")
    parser.add_argument("--origin", default="ALL", help="Airport code, OTHER, or ALL")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--base-url", default=os.environ.get("APP_BASE_URL", ""))
    args = parser.parse_args(argv)
    base_url = args.base_url.strip().rstrip("/")
    token = os.environ.get("SCRAPER_TOKEN", "").strip()
    if not base_url or not token:
        print("APP_BASE_URL or SCRAPER_TOKEN is not set; skipping personal scrapes.")
        return 0
    origin = args.origin.strip().upper() or "ALL"
    base = load_config(Path(args.config))
    try:
        with httpx.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=60,
        ) as client:
            seen: set[str] = set()
            outcome = _drain(client, origin, seen, base)
            if outcome is None:
                worst = 0
                claimed_any = False
                for code in FALLBACK_ORIGINS:
                    step = _drain(client, code, seen, base)
                    if step is None:
                        continue
                    worst = max(worst, step[0])
                    claimed_any = claimed_any or step[1]
            else:
                worst, claimed_any = outcome
            if not claimed_any:
                print("no personal job claimed")
            return worst
    except Exception:
        print("personal scrape request failed", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
