from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).parents[1]


def test_personal_scrape_does_not_block_the_main_chains():
    text = (ROOT / ".github" / "workflows" / "scrape-personal.yml").read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)
    trigger = workflow["on"] if "on" in workflow else workflow[True]
    crons = [item["cron"] for item in trigger["schedule"]]
    assert crons == ["17 6 * * *", "17 9 * * *", "17 16 * * *", "17 22 * * *"]
    assert "workflow_dispatch" in trigger
    job = workflow["jobs"]["personal"]
    assert "strategy" not in job
    assert job["concurrency"]["group"] == "scrape-personal"
    assert job["concurrency"]["cancel-in-progress"] is False
    for spec in workflow["jobs"].values():
        assert spec.get("concurrency", {}).get("group") == "scrape-personal"
    assert "scraper.personal_job" in text
    script = "\n".join(step.get("run", "") for step in job["steps"] if isinstance(step, dict))
    assert "python -m scraper.personal_job" in script
    assert "--origin" not in script
    assert "--limit" not in script
