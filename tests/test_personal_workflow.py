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
    assert "matrix" not in str(workflow["jobs"]["pick"].get("if", ""))
    assert "if" not in workflow["jobs"]["personal"], "matrix is not available in a job-level if"
    pick = workflow["jobs"]["pick"]
    pick_script = "\n".join(step.get("run", "") for step in pick["steps"] if isinstance(step, dict))
    for origin, group in {"BOS": "scrape-BOS", "JFK": "scrape-JFK", "EWR": "scrape-EWR", "OTHER": "scrape-personal"}.items():
        assert f"{origin}) group={group}" in pick_script
    for cron, origin in zip(crons, ["BOS", "JFK", "EWR", "OTHER"]):
        assert f'"{cron}") origin={origin}' in pick_script
    job = workflow["jobs"]["personal"]
    assert job["needs"] == "pick"
    assert "fromJSON(needs.pick.outputs.matrix)" in job["strategy"]["matrix"]
    assert job["concurrency"]["group"] == "${{ matrix.group }}"
    assert job["concurrency"]["cancel-in-progress"] is False
    assert "scraper.personal_job" in text
    script = "\n".join(step.get("run", "") for step in job["steps"] if isinstance(step, dict))
    assert "python -m scraper.personal_job --origin" in script
    assert "--limit" not in script
