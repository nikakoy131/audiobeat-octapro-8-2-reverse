"""Offline tests for app/vm/fidelity.py (rectangle comparison, report shape, images)."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import crop  # noqa: E402
import fidelity  # noqa: E402

LAYOUT = {
    "elements": {
        "a": {"x": 10, "y": 10, "w": 50, "h": 20, "ref": {"x": 10, "y": 10, "w": 50, "h": 20}},
        "b": {"x": 100, "y": 10, "w": 50, "h": 20, "ref": {"x": 100, "y": 10, "w": 50, "h": 20},
              "tol": 10},
        "c": {"x": 200, "y": 10, "w": 50, "h": 20, "ref": {"x": 200, "y": 10, "w": 50, "h": 20}},
    },
    "deliberate_differences": [{"id": "c", "reason": "own artwork"}],
    "fidelity": {"default_tol": 4},
}


def dump(**rects):
    return {"window": {"w": 1200, "h": 700}, "dpr": 1, "elements": rects, "values": {}}


def r(x, y, w=50, h=20):
    return {"x": x, "y": y, "w": w, "h": h}


def test_within_tolerance_passes():
    rep = fidelity.compare(dump(a=r(13, 8), b=r(108, 10), c=r(200, 10)), LAYOUT, "connected")
    assert rep["result"] == "pass" and rep["failed"] == []
    a = next(e for e in rep["elements"] if e["id"] == "a")
    assert (a["dx"], a["dy"], a["dw"], a["dh"], a["tol"], a["ok"]) == (3, -2, 0, 0, 4, True)
    assert rep["baseline"] == "connected" and rep["max_offset"] == 8


def test_beyond_tolerance_fails_and_per_element_tol_is_used():
    rep = fidelity.compare(dump(a=r(15, 10), b=r(111, 10), c=r(200, 10)), LAYOUT, "connected")
    assert rep["result"] == "fail" and rep["failed"] == ["a", "b"]


def test_size_differences_count():
    rep = fidelity.compare(dump(a=r(10, 10, 60, 20), b=r(100, 10), c=r(200, 10)), LAYOUT, "x")
    assert rep["failed"] == ["a"]


def test_deliberate_differences_are_excluded_but_reported():
    rep = fidelity.compare(dump(a=r(10, 10), b=r(100, 10), c=r(300, 90)), LAYOUT, "x")
    c = next(e for e in rep["elements"] if e["id"] == "c")
    assert c["deliberate"] is True and c["ok"] is True
    assert rep["result"] == "pass"


def test_missing_ids_fail():
    rep = fidelity.compare(dump(a=r(10, 10), b=r(100, 10)), LAYOUT, "x")
    assert rep["failed"] == []  # c is deliberate
    rep = fidelity.compare(dump(a=r(10, 10)), LAYOUT, "x")
    assert rep["failed"] == ["b"] and rep["result"] == "fail"
    b = next(e for e in rep["elements"] if e["id"] == "b")
    assert b["ours"] is None and b["ok"] is False


def test_markdown_table_lists_every_element():
    rep = fidelity.compare(dump(a=r(13, 8), b=r(100, 10), c=r(200, 10)), LAYOUT, "connected")
    md = fidelity.to_markdown(rep)
    assert "| a |" in md and "| c |" in md and "pass" in md.lower()


def test_images_side_by_side_and_blend(tmp_path: Path):
    ours = [[(200, 0, 0)] * 6 for _ in range(4)]
    ref = [[(0, 0, 200)] * 6 for _ in range(4)]
    sbs = fidelity.side_by_side(ours, ref)
    assert len(sbs) == 4 and len(sbs[0]) == 12
    assert sbs[0][0] == (200, 0, 0) and sbs[0][6] == (0, 0, 200)
    bl = fidelity.blend(ours, ref)
    assert bl[1][1] == (100, 0, 100)
    out = tmp_path / "x.png"
    crop.write_png(out, sbs)
    assert len(crop.read_rows(out)[0]) == 12


def test_cli_writes_reports(tmp_path: Path):
    lay = tmp_path / "layout.json"
    lay.write_text(json.dumps(LAYOUT))
    d = tmp_path / "dump.json"
    d.write_text(json.dumps(dump(a=r(10, 10), b=r(100, 10), c=r(200, 10))))
    out = tmp_path / "out"
    rc = fidelity.main(["--dump", str(d), "--layout", str(lay), "--out", str(out),
                        "--baseline", "connected", "--allow-any-out"])
    assert rc == 0
    assert json.loads((out / "fidelity.json").read_text())["result"] == "pass"
    assert (out / "fidelity.md").read_text().startswith("#")
