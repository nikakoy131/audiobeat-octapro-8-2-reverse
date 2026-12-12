"""Offline tests for app/vm/visualdiff.py (per-region pixel comparison, local-only output)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import visualdiff  # noqa: E402


def solid(w, h, c):
    return [[c] * w for _ in range(h)]


def paint(rows, x, y, w, h, c):
    for yy in range(y, y + h):
        for xx in range(x, x + w):
            rows[yy][xx] = c


def test_identical_images_score_zero():
    a = solid(20, 10, (10, 20, 30))
    assert visualdiff.mean_abs_diff(a, a) == 0.0


def test_mean_abs_diff_is_fraction_of_full_scale():
    a, b = solid(4, 4, (0, 0, 0)), solid(4, 4, (255, 255, 255))
    assert visualdiff.mean_abs_diff(a, b) == 1.0
    c = solid(4, 4, (51, 51, 51))
    assert abs(visualdiff.mean_abs_diff(a, c) - 0.2) < 1e-9


def test_ink_bbox_finds_non_background_pixels():
    img = solid(30, 20, (0, 0, 40))
    paint(img, 5, 6, 10, 4, (255, 255, 255))
    assert visualdiff.ink_bbox(img) == (5, 6, 10, 4)
    assert visualdiff.ink_bbox(solid(5, 5, (1, 2, 3))) is None


def test_score_regions_reports_offsets_and_overall():
    ours, ref = solid(60, 40, (0, 0, 40)), solid(60, 40, (0, 0, 40))
    paint(ours, 12, 5, 10, 4, (255, 255, 255))
    paint(ref, 10, 5, 10, 4, (255, 255, 255))
    regions = {"left": (0, 0, 30, 40), "right": (30, 0, 30, 40)}
    rows, overall = visualdiff.score_regions(ours, ref, regions)
    left = next(r for r in rows if r["name"] == "left")
    right = next(r for r in rows if r["name"] == "right")
    assert left["mad_pct"] > 0 and right["mad_pct"] == 0
    assert (left["ink_dx"], left["ink_dy"], left["ink_dw"], left["ink_dh"]) == (2, 0, 0, 0)
    assert right["ink_dx"] is None
    assert 0 < overall < left["mad_pct"]


def test_markdown_table_lists_every_region():
    rows, overall = visualdiff.score_regions(
        solid(10, 10, (0, 0, 0)), solid(10, 10, (9, 9, 9)), {"all": (0, 0, 10, 10)})
    md = visualdiff.to_markdown("connected", rows, overall)
    assert "| all |" in md and "overall" in md.lower()


def test_default_regions_fit_the_window():
    for name, (x, y, w, h) in visualdiff.REGIONS.items():
        assert x >= 0 and y >= 0 and x + w <= 1200 and y + h <= 700, name


def test_fidelity_main_writes_visual_report_and_summary_table(tmp_path):
    import json

    import crop
    import fidelity
    import runsummary

    out_root = tmp_path / "run" / "mixer-fidelity"
    ours_png, ref_dir = tmp_path / "ours.png", tmp_path / "ref"
    ref_dir.mkdir()
    crop.write_png(ours_png, solid(1200, 700, (0, 0, 40)))
    big = solid(1600, 1000, (0, 0, 40))
    paint(big, 300, 200, 20, 20, (255, 255, 255))
    crop.write_png(ref_dir / "ref.png", big)
    layout = {"window": {"w": 1200, "h": 700}, "elements": {}, "deliberate_differences": [],
              "fidelity": {"default_tol": 4, "ref_offset": {"x": 200, "y": 150},
                           "baselines": {"connected": "ref.png"}}}
    (tmp_path / "layout.json").write_text(json.dumps(layout))
    (tmp_path / "dump.json").write_text(json.dumps({"elements": {}}))
    fid = out_root / "fidelity-connected"
    rc = fidelity.main(["--dump", str(tmp_path / "dump.json"), "--layout",
                        str(tmp_path / "layout.json"), "--ref-dir", str(ref_dir), "--ours",
                        str(ours_png), "--out", str(fid), "--allow-any-out"])
    assert rc == 0
    rep = json.loads((fid / "visual.json").read_text())
    assert rep["overall_pct"] > 0 and {r["name"] for r in rep["regions"]} == set(visualdiff.REGIONS)
    (out_root / "summary.json").write_text(json.dumps({"result": "pass"}))
    text = "\n".join(runsummary.section(tmp_path / "run", "mixer-fidelity", "pass"))
    assert "Visual difference (connected)" in text and "| topbar |" in text
