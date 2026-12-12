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
    rep = fidelity.compare(
        dump(a=r(10, 10, 60, 20), b=r(100, 10), c=r(200, 10)),
        LAYOUT, "connected")
    assert rep["failed"] == ["a"]


def test_deliberate_differences_are_excluded_but_reported():
    rep = fidelity.compare(dump(a=r(10, 10), b=r(100, 10), c=r(300, 90)), LAYOUT, "connected")
    c = next(e for e in rep["elements"] if e["id"] == "c")
    assert c["deliberate"] is True and c["ok"] is True
    assert rep["result"] == "pass"


def test_missing_ids_fail():
    rep = fidelity.compare(dump(a=r(10, 10), b=r(100, 10)), LAYOUT, "connected")
    assert rep["failed"] == []  # c is deliberate
    rep = fidelity.compare(dump(a=r(10, 10)), LAYOUT, "connected")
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


# --- feature 003: per-baseline element lists and regions ----------------------------------------

BASELINED = {
    "elements": {
        "a": {"x": 10, "y": 10, "w": 50, "h": 20, "ref": {"x": 10, "y": 10, "w": 50, "h": 20}},
        "dlg": {"x": 100, "y": 10, "w": 50, "h": 20, "ref": {"x": 100, "y": 10, "w": 50, "h": 20},
                "baselines": ["bridge"]},
        "both": {"x": 200, "y": 10, "w": 50, "h": 20, "ref": {"x": 200, "y": 10, "w": 50, "h": 20},
                 "baselines": ["connected", "bridge"]},
    },
    "deliberate_differences": [],
    "fidelity": {"default_tol": 4},
}


def test_compare_uses_only_elements_listing_the_baseline():
    d = dump(dlg=r(100, 10), both=r(200, 10))
    rep = fidelity.compare(d, BASELINED, "bridge")
    assert [e["id"] for e in rep["elements"]] == ["dlg", "both"] and rep["result"] == "pass"
    rep = fidelity.compare(dump(a=r(10, 10), both=r(200, 10)), BASELINED, "connected")
    assert [e["id"] for e in rep["elements"]] == ["a", "both"] and rep["result"] == "pass"


def test_absent_baselines_mean_connected_and_disconnected_so_002_is_unchanged():
    rep = fidelity.compare(dump(a=r(10, 10), c=r(0, 0), b=r(0, 0)), LAYOUT, "disconnected")
    assert [e["id"] for e in rep["elements"]] == ["a", "b", "c"]
    rep = fidelity.compare(dump(), BASELINED, "route")
    assert rep["elements"] == [] and rep["result"] == "pass"


def test_regions_for_a_baseline_come_from_the_layout():
    lay = {**BASELINED, "fidelity": {"default_tol": 4, "regions": {
        "bridge": {"dialog": [0, 0, 4, 2]}}}}
    assert fidelity.regions_for(lay, "bridge") == {"dialog": (0, 0, 4, 2)}
    assert fidelity.regions_for(lay, "connected") is None


def test_cli_scores_dialog_regions_when_images_are_given(tmp_path: Path):
    import visualdiff

    lay = {**BASELINED, "window": {"w": 1200, "h": 700},
           "fidelity": {"default_tol": 4, "ref_offset": {"x": 0, "y": 0},
                        "baselines": {"bridge": "ref.png"},
                        "regions": {"bridge": {"dialog": [0, 0, 4, 2]}}}}
    (tmp_path / "layout.json").write_text(json.dumps(lay))
    (tmp_path / "dump.json").write_text(json.dumps(dump(dlg=r(100, 10), both=r(200, 10))))
    img = [[(10, 20, 30)] * 1200 for _ in range(700)]
    crop.write_png(tmp_path / "ref.png", img)
    crop.write_png(tmp_path / "ours.png", img)
    out = tmp_path / "out"
    rc = fidelity.main(["--dump", str(tmp_path / "dump.json"),
                        "--layout", str(tmp_path / "layout.json"),

                        "--baseline", "bridge", "--ref-dir", str(tmp_path),
                        "--ours", str(tmp_path / "ours.png"),
                        "--out", str(out), "--allow-any-out"])
    assert rc == 0
    vis = json.loads((out / "visual.json").read_text())
    assert [x["name"] for x in vis["regions"]] == ["dialog"] and vis["overall_pct"] == 0.0
    assert visualdiff.REGIONS  # default regions untouched
