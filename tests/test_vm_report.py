"""app/vm/report.py: metric tables between markers; the narrative stays untouched."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import report  # noqa: E402


def rec(target, metric, value, unit="x", **kw):
    return {"target": target, "metric": metric, "value": value, "unit": unit,
            "environment": {}, "date": "2026-12-10T00:00:00Z", **kw}


SOURCES = {
    "proto-web.json": [
        rec("proto-web", "start_to_ready_ms", 2500, "ms"),
        rec("proto-web", "start_to_ready_ms", 2000, "ms"),  # latest wins
        rec("proto-web", "fps_drag", 28, "fps"),
        rec("proto-web", "bundle_bytes", 9_000_000, "bytes"),
    ],
    "proto-slint.json": [
        rec("proto-slint", "start_to_ready_ms", 800, "ms"),
        rec("proto-slint", "fps_drag", 60, "fps"),
        rec("proto-slint", "release_to_packet_ms", 150, "ms"),
    ],
    "build-times.json": [
        rec("tauri", "build_seconds", 480.0, "s"),
        rec("slint", "build_seconds", 200.0, "s"),
    ],
    "engine-linux.json": [rec("engine-linux", "size_disk_bytes", 27_070_123, "bytes")],
}


def test_latest_record_wins_and_missing_is_dash():
    t = report.render_tables(SOURCES)
    row = next(line for line in t.splitlines() if line.startswith("| start_to_ready"))
    assert "2000" in row and "2500" not in row and "800" in row
    cpu = next(line for line in t.splitlines() if line.startswith("| cpu_idle"))
    assert cpu.count("n/a") >= 2


def test_pass_fail_against_targets():
    t = report.render_tables(SOURCES)
    fps = next(line for line in t.splitlines() if line.startswith("| fps_drag"))
    assert "A fail" in fps and "B pass" in fps  # target >= 30
    rel = next(line for line in t.splitlines() if line.startswith("| release_to_packet"))
    assert "B fail" in rel  # target <= 100
    ready = next(line for line in t.splitlines() if line.startswith("| start_to_ready"))
    assert "A pass" in ready and "B pass" in ready  # target <= 3000


def test_every_number_names_its_source_file():
    t = report.render_tables(SOURCES)
    assert "proto-web.json" in t and "proto-slint.json" in t
    assert "build-times.json" in t and "engine-linux.json" in t


def test_update_replaces_only_between_markers():
    text = "intro\n<!-- metrics:begin -->\nOLD\n<!-- metrics:end -->\nnarrative stays\n"
    out = report.update_report(text, "NEW TABLE")
    expect = "intro\n<!-- metrics:begin -->\nNEW TABLE\n<!-- metrics:end -->\nnarrative stays\n"
    assert out == expect
    assert report.update_report(out, "NEW TABLE") == out  # idempotent


def test_missing_markers_is_an_error():
    with pytest.raises(ValueError):
        report.update_report("no markers here", "x")
