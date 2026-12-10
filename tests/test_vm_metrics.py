"""Offline test for app/vm/metrics.py (Measurement records)."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import metrics  # noqa: E402


def test_append_builds_list_of_measurements(tmp_path):
    f = tmp_path / "metrics" / "build-times.json"
    assert metrics.main([str(f), "engine", "build_seconds", "12.5", "s"]) == 0
    metrics.append(f, "tauri", "build_seconds", 99, "s", target_value=300)
    recs = json.loads(f.read_text())
    assert [r["target"] for r in recs] == ["engine", "tauri"]
    assert recs[0]["metric"] == "build_seconds" and recs[0]["value"] == 12.5
    assert recs[1]["target_value"] == 300
    assert {"target", "metric", "value", "unit", "environment", "date"} <= set(recs[0])
