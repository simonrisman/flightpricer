from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from scraper.config import load_config
from scraper.main import run
from scraper.personal_job import searches_for_job, write_job_config

ROOT = Path(__file__).parents[1]


def _job():
    return {
        "origin": "BOS",
        "dest": "BOG",
        "label": "Bogotá",
        "window_start": "2027-03-22",
        "window_end": "2027-03-23",
        "trip_length_days": list(range(7, 16)),
    }


def test_personal_job_logs_omit_windows_and_tokens(monkeypatch, capsys):
    secret = "super-secret-token-value"
    window = "2027-03-22"
    monkeypatch.setenv("SCRAPER_TOKEN", secret)

    class Response:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    class Client:
        def __init__(self, **_kwargs):
            return None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, path, json=None):
            if path.endswith("/claim"):
                return Response(
                    {
                        "jobs": [
                            {
                                "id": "job1",
                                "origin": "BOS",
                                "dest": "BOG",
                                "window_start": window,
                                "window_end": "2027-04-10",
                            }
                        ]
                    }
                )
            return Response({"ok": True})

    monkeypatch.setattr("scraper.personal_job.httpx.Client", Client)
    monkeypatch.setattr(
        "scraper.personal_job.execute_job",
        lambda job, base: [{"price": 510, "origin": "BOS", "dest": "BOG", "depart": window}],
    )
    from scraper.personal_job import main

    assert main(["--origin", "BOS", "--base-url", "https://app.example.test"]) == 0
    captured = capsys.readouterr()
    blob = captured.out + captured.err
    assert window not in blob
    assert secret not in blob
    assert "510" not in blob
    assert "personal job saved" in blob


def test_scrape_output_stays_out_of_the_actions_log(capsys):
    from scraper.personal_job import _quiet

    with _quiet():
        print("BOS|BOG|2027-03-22 secret-token")
    assert "2027-03-22" not in capsys.readouterr().out


def test_personal_job_skips_when_the_app_is_not_configured(monkeypatch):
    monkeypatch.delenv("APP_BASE_URL", raising=False)
    monkeypatch.delenv("SCRAPER_TOKEN", raising=False)
    from scraper.personal_job import main

    assert main(["--origin", "BOS", "--base-url", ""]) == 0


def test_bos_dca_january_window_expands():
    base = load_config(ROOT / "config.yaml")
    searches = searches_for_job(
        {
            "origin": "BOS",
            "dest": "DCA",
            "label": "DCA",
            "window_start": "2027-01-15",
            "window_end": "2027-01-17",
            "trip_length_days": list(range(7, 16)),
        },
        base,
        date(2026, 11, 29),
    )
    assert len(searches) == 27
    assert {item.depart for item in searches} == {
        date(2027, 1, 15),
        date(2027, 1, 16),
        date(2027, 1, 17),
    }
    assert {item.origin for item in searches} == {"BOS"}
    assert {item.dest for item in searches} == {"DCA"}


def test_personal_job_claims_every_origin_until_the_queue_is_empty(monkeypatch, capsys):
    window = "2027-01-15"
    calls: list[tuple[str, dict]] = []

    class Response:
        def __init__(self, payload, status_code=200):
            self.payload = payload
            self.status_code = status_code

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"status {self.status_code}")

        def json(self):
            return self.payload

    class Client:
        def __init__(self, **_kwargs):
            return None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, path, json=None):
            calls.append((path, json or {}))
            if path.endswith("/claim"):
                completed = [body for claim_path, body in calls if str(claim_path).endswith("/complete")]
                if completed:
                    return Response({"jobs": []})
                return Response(
                    {
                        "jobs": [
                            {
                                "id": "job-dca",
                                "origin": "BOS",
                                "dest": "DCA",
                                "label": "DCA",
                                "window_start": window,
                                "window_end": "2027-01-17",
                                "trip_length_days": [7],
                            }
                        ]
                    }
                )
            return Response({"ok": True})

    monkeypatch.setenv("SCRAPER_TOKEN", "super-secret-token-value")
    monkeypatch.setattr("scraper.personal_job.httpx.Client", Client)
    monkeypatch.setattr(
        "scraper.personal_job.execute_job",
        lambda job, base: [{"price": 180, "origin": "BOS", "dest": "DCA", "depart": window}],
    )
    from scraper.personal_job import main

    assert main(["--base-url", "https://app.example.test"]) == 0
    captured = capsys.readouterr()
    blob = captured.out + captured.err
    assert window not in blob
    assert "super-secret-token-value" not in blob
    assert "180" not in blob
    assert "DCA" not in blob
    assert "personal job saved 1" in blob
    claims = [body for path, body in calls if path.endswith("/claim")]
    assert [body["origin"] for body in claims] == ["ALL", "ALL"]
    assert claims[1]["exclude"] == ["job-dca"]


def test_personal_job_falls_back_to_each_origin_when_all_is_rejected(monkeypatch, capsys):
    window = "2027-01-15"
    calls: list[tuple[str, dict]] = []

    class Response:
        def __init__(self, payload, status_code=200):
            self.payload = payload
            self.status_code = status_code

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"status {self.status_code}")

        def json(self):
            return self.payload

    class Client:
        def __init__(self, **_kwargs):
            return None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, path, json=None):
            calls.append((path, json or {}))
            if not path.endswith("/claim"):
                return Response({"ok": True})
            origin = (json or {}).get("origin")
            if origin == "ALL":
                return Response({"error": "origin must be an airport code or OTHER."}, status_code=400)
            if origin == "BOS" and not any(body.get("origin") == "BOS" for _path, body in calls[:-1] if _path.endswith("/claim")):
                return Response(
                    {
                        "jobs": [
                            {
                                "id": "job-dca",
                                "origin": "BOS",
                                "dest": "DCA",
                                "window_start": window,
                                "window_end": "2027-01-17",
                            }
                        ]
                    }
                )
            return Response({"jobs": []})

    monkeypatch.setenv("SCRAPER_TOKEN", "token")
    monkeypatch.setattr("scraper.personal_job.httpx.Client", Client)
    monkeypatch.setattr(
        "scraper.personal_job.execute_job",
        lambda job, base: [{"price": 180, "depart": window}],
    )
    from scraper.personal_job import main

    assert main(["--base-url", "https://app.example.test"]) == 0
    blob = capsys.readouterr().out + capsys.readouterr().err
    assert window not in blob
    assert "personal job saved 1" in blob
    origins = [body["origin"] for path, body in calls if path.endswith("/claim")]
    assert origins[0] == "ALL"
    assert "BOS" in origins
    assert origins[-3:] == ["JFK", "EWR", "OTHER"]


def test_personal_job_expands_only_the_uncovered_window(tmp_path):
    base = load_config(ROOT / "config.yaml")
    job = _job()
    searches = searches_for_job(job, base, date(2026, 11, 29))
    departs = {item.depart for item in searches}
    assert departs == {date(2027, 3, 22), date(2027, 3, 23)}
    assert date(2027, 3, 21) not in departs
    assert {item.origin for item in searches} == {"BOS"}
    assert {item.dest for item in searches} == {"BOG"}

    path = tmp_path / "config.yaml"
    write_job_config(job, base, path)
    code = run(
        [
            "--price-pass",
            "--dry-run",
            "--config",
            str(path),
            "--data-dir",
            str(tmp_path / "data"),
            "--today",
            "2026-11-29",
        ]
    )
    assert code == 0
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert loaded["routes"][0]["depart_window"] == {"start": "2027-03-22", "end": "2027-03-23"}
