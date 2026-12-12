#!/usr/bin/env python3
"""Fidelity check: our window's element rectangles against the original's reference rectangles.

    fidelity.py --dump layout-dump.json --layout app/shared/layout.json [--baseline connected]
                [--ref-dir DIR --ours screenshot.png] --out DIR

Compares the window-relative rectangles of the app's layout dump with the `ref` rectangle of every
element in layout.json (tolerance: the element's `tol` or fidelity.default_tol). Elements listed
in `deliberate_differences` are reported but never fail. Writes fidelity.json and fidelity.md;
with --ref-dir and --ours also side-by-side.png and blend.png (local-only images of the
proprietary original: output only under app/vm/out/).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crop  # noqa: E402
import visualdiff  # noqa: E402

Rect = dict[str, float]


def _delta(ours: Rect, ref: Rect) -> tuple[float, float, float, float]:
    return (ours["x"] - ref["x"], ours["y"] - ref["y"], ours["w"] - ref["w"], ours["h"] - ref["h"])


def _num(v: float) -> float | int:
    return int(v) if float(v).is_integer() else round(v, 1)


DEFAULT_BASELINES = ("connected", "disconnected")


def regions_for(layout: dict[str, Any], baseline: str) -> dict[str, tuple[int, int, int, int]] | None:
    """Pixel-comparison regions of a baseline (fidelity.regions); None = the main-window defaults."""
    regs = layout.get("fidelity", {}).get("regions", {}).get(baseline)
    return None if regs is None else {k: (int(v[0]), int(v[1]), int(v[2]), int(v[3])) for k, v in regs.items()}


def compare(dump: dict[str, Any], layout: dict[str, Any], baseline: str) -> dict[str, Any]:
    default_tol = layout.get("fidelity", {}).get("default_tol", 4)
    deliberate = {d["id"] for d in layout.get("deliberate_differences", [])}
    ours_all = dump.get("elements", {})
    rows: list[dict[str, Any]] = []
    for eid, spec in layout["elements"].items():
        if baseline not in spec.get("baselines", DEFAULT_BASELINES):
            continue  # not part of this screenshot (element lists per baseline, feature 003)
        ref, tol = spec["ref"], spec.get("tol", default_tol)
        ours = ours_all.get(eid)
        row: dict[str, Any] = {"id": eid, "ours": ours, "ref": ref, "tol": tol,
                               "deliberate": eid in deliberate}
        if ours is None:
            row.update(dx=None, dy=None, dw=None, dh=None, ok=row["deliberate"])
        else:
            dx, dy, dw, dh = (_num(v) for v in _delta(ours, ref))
            worst = max(abs(dx), abs(dy), abs(dw), abs(dh))
            row.update(dx=dx, dy=dy, dw=dw, dh=dh, ok=row["deliberate"] or worst <= tol)
        rows.append(row)
    offs = [max(abs(r["dx"]), abs(r["dy"]), abs(r["dw"]), abs(r["dh"]))
            for r in rows if r["dx"] is not None and not r["deliberate"]]
    failed = [r["id"] for r in rows if not r["ok"]]
    return {"baseline": baseline, "elements": rows, "max_offset": max(offs) if offs else 0,
            "failed": failed, "result": "pass" if not failed else "fail"}


def to_markdown(rep: dict[str, Any]) -> str:
    n = len(rep["elements"])
    delib = sum(1 for e in rep["elements"] if e["deliberate"])
    within = sum(1 for e in rep["elements"] if e["ok"] and not e["deliberate"])
    lines = [f"# Fidelity: {rep['baseline']} - {rep['result']}", "",
             f"{within} of {n - delib} compared elements within tolerance, {delib} deliberate "
             f"difference(s), largest offset {rep['max_offset']} px.", "",
             "| id | dx | dy | dw | dh | tol | ok | deliberate |", "|---|---|---|---|---|---|---|---|"]
    for e in rep["elements"]:
        cells = ["-" if e[k] is None else e[k] for k in ("dx", "dy", "dw", "dh")]
        lines.append(f"| {e['id']} | " + " | ".join(str(c) for c in cells)
                     + f" | {e['tol']} | {'yes' if e['ok'] else 'NO'} | "
                     + f"{'yes' if e['deliberate'] else ''} |")
    if rep["failed"]:
        lines += ["", "Failed: " + ", ".join(rep["failed"])]
    return "\n".join(lines) + "\n"


def side_by_side(ours: crop.Rows, ref: crop.Rows) -> crop.Rows:
    return [a + b for a, b in zip(ours, ref, strict=False)]


def blend(ours: crop.Rows, ref: crop.Rows) -> crop.Rows:
    return [[tuple((p + q) // 2 for p, q in zip(a, b, strict=True)) for a, b in zip(ra, rb, strict=False)]
            for ra, rb in zip(ours, ref, strict=False)]  # type: ignore[misc]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dump", required=True)
    ap.add_argument("--layout", required=True)
    ap.add_argument("--baseline", default="connected")
    ap.add_argument("--ref-dir")
    ap.add_argument("--ours", help="our full-screen screenshot (window at 0,0)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--allow-any-out", action="store_true", help="tests only")
    a = ap.parse_args(argv)
    layout = json.loads(Path(a.layout).read_text())
    rep = compare(json.loads(Path(a.dump).read_text()), layout, a.baseline)
    out = Path(a.out)
    if not a.allow_any_out:
        crop.check_out_path(out / "x")
    out.mkdir(parents=True, exist_ok=True)
    (out / "fidelity.json").write_text(json.dumps(rep, indent=1) + "\n")
    (out / "fidelity.md").write_text(to_markdown(rep))
    if a.ref_dir and a.ours:
        win, off = layout["window"], layout["fidelity"]["ref_offset"]
        ref_png = Path(a.ref_dir) / layout["fidelity"]["baselines"][a.baseline]
        if ref_png.exists():
            ours = crop.crop_rows(crop.read_rows(Path(a.ours)), 0, 0, win["w"], win["h"])
            ref = crop.crop_rows(crop.read_rows(ref_png), off["x"], off["y"], win["w"], win["h"])
            crop.write_png(out / "side-by-side.png", side_by_side(ours, ref))
            crop.write_png(out / "blend.png", blend(ours, ref))
            vrows, overall = visualdiff.score_regions(ours, ref, regions_for(layout, a.baseline))
            (out / "visual.json").write_text(json.dumps(
                {"baseline": a.baseline, "overall_pct": overall, "regions": vrows}, indent=1) + "\n")
            (out / "visual.md").write_text(visualdiff.to_markdown(a.baseline, vrows, overall))
            print(f"visual {a.baseline}: overall mean abs colour difference {overall:.2f} %")
        else:
            print(f"fidelity: reference image {ref_png} not found, images skipped", file=sys.stderr)
    print(f"fidelity {a.baseline}: {rep['result']} (max offset {rep['max_offset']} px, "
          f"{len(rep['failed'])} failed)")
    return 0 if rep["result"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
