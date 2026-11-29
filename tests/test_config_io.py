from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from scraper.config import load_config, public_config

ROOT = Path(__file__).parents[1]


def test_published_config_json_matches_yaml():
    published = json.loads((ROOT / "site" / "data" / "config.json").read_text(encoding="utf-8"))
    assert published == public_config(load_config(ROOT / "config.yaml"))


def test_dashboard_helpers_describe_trip_lengths():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is required to check the dashboard helpers")
    config = load_config(ROOT / "config.yaml")
    payload = public_config(config)
    script = r"""
const fs = require("fs");
const vm = require("vm");
const context = {};
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), context);
const config = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
if (context.daysBetween("2027-03-01", "2027-03-31") !== 30) throw new Error("days");
const bog = config.routes.find((route) => route.id === "bog");
if (context.nightsLabel(bog) !== "7\u201315 nights") throw new Error("bog nights " + context.nightsLabel(bog));
const tbs = config.routes.find((route) => route.id === "tbs");
if (context.nightsLabel(tbs) !== "14\u201317 nights") throw new Error("tbs nights " + context.nightsLabel(tbs));
const normalized = context.normalizeConfig(config);
if (normalized.routes[0].depart_window.start !== "2027-03-01") throw new Error("start");
if (typeof context.emitYaml !== "undefined") throw new Error("yaml emitter should be gone");
"""
    source = Path("/tmp/flightpricer-public.json")
    source.write_text(json.dumps(payload), encoding="utf-8")
    completed = subprocess.run(
        [node, "-e", script, str(ROOT / "site" / "config-io.js"), str(source)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
