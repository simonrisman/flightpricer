from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).parents[1]


def test_personal_scrape_waits_behind_the_matching_origin():
    text = (ROOT / ".github" / "workflows" / "scrape-personal.yml").read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)
    trigger = workflow["on"] if "on" in workflow else workflow[True]
    crons = [item["cron"] for item in trigger["schedule"]]
    assert crons == ["0 16 * * *", "0 22 * * *", "0 6 * * *", "0 9 * * *"]
    job = workflow["jobs"]["personal"]
    groups = {row["origin"]: row["group"] for row in job["strategy"]["matrix"]["include"]}
    assert groups == {"BOS": "scrape-BOS", "JFK": "scrape-JFK", "EWR": "scrape-EWR", "OTHER": "scrape-personal"}
    assert job["concurrency"]["group"] == "${{ matrix.group }}"
    assert job["concurrency"]["cancel-in-progress"] is False
    assert "scraper.personal_job" in text
    script = "\n".join(step.get("run", "") for step in job["steps"] if isinstance(step, dict))
    assert "python -m scraper.personal_job --origin" in script
    assert "--limit" not in script
