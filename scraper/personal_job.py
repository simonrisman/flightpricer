"""Run one personal scrape job with the same price pass as the main list.

GitHub Actions calls this on a staggered schedule. It claims at most one
deduped job for an origin, then uses scraper.main --price-pass, which already
applies the delay, throttle backoff, and failed-date cooldown.
"""

from __future__ import annotations

import argparse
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


@contextmanager
def _quiet():
    """Hide scrape logs. Personal windows and fares must not reach public Actions logs."""
    with open(os.devnull, "w", encoding="utf-8") as sink, redirect_stdout(sink), redirect_stderr(sink):
        yield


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
        with _quiet():
            code = run(argv)
        latest_path = data_dir / "latest.json"
        latest = json.loads(latest_path.read_text(encoding="utf-8")) if latest_path.exists() else {}
        rows = result_rows(latest)
        if code != 0 and not rows:
            raise RuntimeError("scrape failed")
        return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Claim and scrape one personal flight window.")
    parser.add_argument("--origin", required=True)
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--base-url", default=os.environ.get("APP_BASE_URL", ""))
    args = parser.parse_args(argv)
    base_url = args.base_url.strip().rstrip("/")
    token = os.environ.get("SCRAPER_TOKEN", "").strip()
    if not base_url or not token:
        print("APP_BASE_URL or SCRAPER_TOKEN is not set; skipping personal scrapes.")
        return 0
    base = load_config(Path(args.config))
    try:
        with httpx.Client(
            base_url=base_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=60,
        ) as client:
            claimed = client.post("/api/internal/jobs/claim", json={"origin": args.origin, "limit": 1})
            claimed.raise_for_status()
            jobs = claimed.json().get("jobs") or []
            if not jobs:
                print("no personal job claimed")
                return 0
            worst = 0
            for job in jobs:
                print("personal job started", flush=True)
                try:
                    rows = execute_job(job, base)
                    done = client.post(f"/api/internal/jobs/{job['id']}/complete", json={"searches": rows})
                    done.raise_for_status()
                    print("personal job saved", flush=True)
                except Exception:
                    worst = 1
                    print("personal job failed", flush=True)
                    try:
                        client.post(f"/api/internal/jobs/{job['id']}/fail", json={"error": "scrape failed"})
                    except Exception:
                        print("could not report the failure", flush=True)
            return worst
    except Exception:
        print("personal scrape request failed", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
