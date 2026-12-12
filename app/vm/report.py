#!/usr/bin/env python3
"""Render the metric tables of decision-report.md from the metrics JSON files.

CLI: report.py <metrics-dir> <decision-report.md>
reads proto-web.json, proto-slint.json, engine-linux.json, build-times.json from the directory
and rewrites only the text between <!-- metrics:begin --> and <!-- metrics:end -->.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

BEGIN, END = "<!-- metrics:begin -->", "<!-- metrics:end -->"

# (metric, source-kind, unit label, default target, direction)  direction: "max" value must be
# <= target, "min" value must be >= target, None = informational.
ROWS: list[tuple[str, str, str, float | None, str | None]] = [
    ("bundle_bytes", "proto", "bytes", None, None),
    ("size_disk_bytes", "engine", "bytes", 40_000_000, "max"),
    ("start_to_ready_ms", "proto", "ms", 3000, "max"),
    ("rss_idle_kib", "proto", "KiB", None, None),
    ("rss_drag_kib", "proto", "KiB", None, None),
    ("cpu_idle_pct", "proto", "% of one core", 3, "max"),
    ("cpu_drag_pct", "proto", "% of one core", None, None),
    ("fps_drag", "proto", "fps", 30, "min"),
    ("release_to_packet_ms", "proto", "ms", 100, "max"),
    ("build_seconds", "build", "s", None, None),
]
PROTO = {"A": ("proto-web.json", "proto-web", "tauri"), "B": ("proto-slint.json", "proto-slint", "slint")}


def latest(records: list[dict], target: str, metric: str) -> dict | None:
    found = [r for r in records if r.get("target") == target and r.get("metric") == metric]
    return found[-1] if found else None


def _fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:.1f}"


def _verdict(value: float, target: float | None, direction: str | None) -> str:
    if target is None or direction is None:
        return ""
    ok = value <= target if direction == "max" else value >= target
    return "pass" if ok else "fail"


def render_tables(sources: dict[str, list[dict]]) -> str:
    lines = [
        "| metric | unit | A (web) | B (Slint) | target | result | source |",
        "|---|---|---|---|---|---|---|",
    ]
    for metric, kind, unit, default_target, direction in ROWS:
        cells, verdicts, srcs = {}, [], []
        target = default_target
        for side, (fname, ptarget, btarget) in PROTO.items():
            if kind == "engine":
                recs, tgt, fname = sources.get("engine-linux.json", []), "engine-linux", "engine-linux.json"
                if side == "B":  # the engine is shared; show it once under A
                    cells[side] = "(same)"
                    continue
            elif kind == "build":
                recs, tgt, fname = sources.get("build-times.json", []), btarget, "build-times.json"
            else:
                recs, tgt = sources.get(fname, []), ptarget
            r = latest(recs, tgt, metric)
            if r is None:
                cells[side] = "n/a"
                continue
            cells[side] = _fmt(r["value"])
            srcs.append(fname)
            if r.get("target_value") is not None:
                target = r["target_value"]
            v = _verdict(r["value"], target, direction)
            if v:
                verdicts.append(f"{side} {v}")
        t_cell = f"{'<=' if direction == 'max' else '>='} {_fmt(target)}" if target is not None and direction else "-"
        lines.append(
            f"| {metric} | {unit} | {cells['A']} | {cells['B']} | {t_cell} | "
            f"{', '.join(verdicts) or '-'} | {', '.join(sorted(set(srcs))) or '-'} |"
        )
    return "\n".join(lines)


def update_report(text: str, tables: str) -> str:
    b, e = text.find(BEGIN), text.find(END)
    if b < 0 or e < 0 or e < b:
        raise ValueError(f"decision report lacks the {BEGIN} / {END} markers")
    return text[: b + len(BEGIN)] + "\n" + tables + "\n" + text[e:]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    mdir, report_path = Path(args[0]), Path(args[1])
    sources = {}
    for name in ("proto-web.json", "proto-slint.json", "engine-linux.json", "build-times.json"):
        p = mdir / name
        sources[name] = json.loads(p.read_text()) if p.exists() else []
    report_path.write_text(update_report(report_path.read_text(), render_tables(sources)))
    print(f"report: updated {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
