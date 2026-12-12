"""Offline tests for app/vm/runsummary.py."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import runsummary  # noqa: E402


def _scenario(run: Path, name: str, result: str, with_fid: bool = False) -> None:
    d = run / name
    d.mkdir(parents=True)
    (d / "01-open.png").write_bytes(b"x")
    (d / "summary.json").write_text(json.dumps({"result": result, "packet_check": {
        "match": 3, "match_star": 0, "mismatch": 0, "no_builder": 0,
        "expectations": [{"name": "no_writes", "ok": True, "detail": "0 write packet(s)"}]}}))
    if with_fid:
        (d / "fidelity-connected").mkdir()
        (d / "fidelity-connected" / "fidelity.json").write_text(json.dumps({
            "baseline": "connected", "result": "pass", "max_offset": 2, "failed": [],
            "elements": [{"id": "logo", "deliberate": True, "ok": True},
                         {"id": "connect", "deliberate": False, "ok": True}]}))


def test_main_writes_one_section_per_scenario_with_links_and_fidelity(tmp_path):
    _scenario(tmp_path, "mixer-connect", "pass")
    _scenario(tmp_path, "mixer-fidelity", "pass", with_fid=True)
    metrics = tmp_path / "app.json"
    metrics.write_text(json.dumps([{"metric": "fps_drag", "value": 35.5, "unit": "fps",
                                    "target_value": 30}]))
    assert runsummary.main([str(tmp_path), "mixer-connect", "mixer-fidelity", "mixer-eq",
                            "--metrics", str(metrics)]) == 0
    text = (tmp_path / "summary.md").read_text()
    assert "| mixer-connect | pass |" in text and "| mixer-eq | not run |" in text
    assert "[01-open.png](mixer-connect/01-open.png)" in text
    assert "- OK no_writes: 0 write packet(s)" in text
    assert "Fidelity (connected): pass, 1 of 1 elements within tolerance" in text
    assert "deliberate differences: logo" in text
    assert "| fps_drag | 35.5 | fps | 30 |" in text


def test_timing_lines_and_per_baseline_fidelity(tmp_path):
    _scenario(tmp_path, "dialogs-fidelity", "pass")
    d = tmp_path / "dialogs-fidelity"
    for b in ("route", "bridge"):
        (d / f"fidelity-{b}").mkdir()
        (d / f"fidelity-{b}" / "fidelity.json").write_text(json.dumps({
            "baseline": b, "result": "pass", "max_offset": 1, "failed": [],
            "elements": [{"id": "x", "deliberate": False, "ok": True}]}))
    (d / "steps.jsonl").write_text("\n".join([
        json.dumps({"n": 1, "name": "open", "ok": True}),
        json.dumps({"n": 2, "name": "route: click to dump", "ok": True, "ms": 210,
                    "limit_ms": 300}),
        json.dumps({"n": 3, "name": "bridge: click to dump", "ok": False, "ms": 450,
                    "limit_ms": 300}),
    ]) + "\n")
    assert runsummary.main([str(tmp_path), "dialogs-fidelity"]) == 0
    md = (tmp_path / "summary.md").read_text()
    assert "Fidelity (route)" in md and "Fidelity (bridge)" in md
    assert "Timing: route: click to dump 210 ms (limit 300 ms)" in md
    assert "Timing: bridge: click to dump 450 ms (limit 300 ms) FAIL" in md
