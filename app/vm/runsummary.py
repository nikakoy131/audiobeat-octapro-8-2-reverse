#!/usr/bin/env python3
"""Write summary.md of a run-all run: one section per scenario (stdlib only).

CLI: runsummary.py <run-dir> <scenario>... [--metrics app.json]
Per scenario: result, packet check, every expectation, links to every screenshot, the fidelity
table when the scenario produced one; then the metrics of the last `measure.sh app` run.
The links are relative, so the file works inside the git-ignored run directory (local only).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def _load(p: Path) -> dict[str, Any]:
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {}


def section(run: Path, name: str, result: str) -> list[str]:
    d = run / name
    summ = _load(d / "summary.json")
    out = [f"## {name} - {result}", ""]
    pc = summ.get("packet_check")
    if pc:
        out.append(f"Packet check: {pc.get('match', 0)} match, {pc.get('match_star', 0)} match*, "
                   f"{pc.get('mismatch', 0)} mismatch, {pc.get('no_builder', 0)} without builder.")
        out.append("")
        for e in pc.get("expectations", []):
            out.append(f"- {'OK' if e.get('ok') else 'FAIL'} {e.get('name')}: {e.get('detail', '')}")
        out.append("")
    try:
        steps = [json.loads(x) for x in (d / "steps.jsonl").read_text().splitlines() if x.strip()]
    except (OSError, ValueError):
        steps = []
    timed = [x for x in steps if "ms" in x]
    for x in timed:  # SC-003: click-to-result timings recorded by the dialog scenarios
        out.append(f"Timing: {x['name']} {x['ms']} ms (limit {x.get('limit_ms', '-')} ms)"
                   + ("" if x.get("ok", True) else " FAIL"))
    if timed:
        out.append("")
    for fid in sorted(d.glob("fidelity-*/fidelity.json")):
        rep = _load(fid)
        els = rep.get("elements", [])
        delib = [e["id"] for e in els if e.get("deliberate")]
        within = sum(1 for e in els if e.get("ok") and not e.get("deliberate"))
        out += [f"Fidelity ({rep.get('baseline')}): {rep.get('result')}, {within} of "
                f"{len(els) - len(delib)} elements within tolerance, largest offset "
                f"{rep.get('max_offset')} px; deliberate differences: {', '.join(delib) or 'none'}.",
                f"Details: [{fid.parent.name}/fidelity.md]({name}/{fid.parent.name}/fidelity.md)", ""]
    for vis in sorted(d.glob("fidelity-*/visual.json")):
        v = _load(vis)
        out += [f"Visual difference ({v.get('baseline')}): overall {v.get('overall_pct')} % "
                "mean abs colour difference (regions include the deliberate artwork).", "",
                "| region | diff % | ink dx | ink dy | ink dw | ink dh |", "|---|---|---|---|---|---|"]
        for r in v.get("regions", []):
            cells = ["-" if r.get(k) is None else str(r[k])
                     for k in ("ink_dx", "ink_dy", "ink_dw", "ink_dh")]
            out.append(f"| {r['name']} | {r['mad_pct']} | " + " | ".join(cells) + " |")
        out.append("")
    shots = sorted(p.name for p in d.glob("*.png") if "termwin" not in p.name and "probe" not in p.name)
    if shots:
        out.append("Screenshots: " + " ".join(f"[{s}]({name}/{s})" for s in shots))
        out.append("")
    return out


def render(run: Path, scenarios: list[str], results: dict[str, str], metrics: list[dict] | None) -> str:
    lines = [f"# Scenario run {run.name}", "", "| scenario | result |", "|---|---|"]
    lines += [f"| {s} | {results.get(s, 'not run')} |" for s in scenarios]
    lines.append("")
    for s in scenarios:
        lines += section(run, s, results.get(s, "not run"))
    if metrics:
        lines += ["## metrics (measure.sh app)", "", "| metric | value | unit | target |", "|---|---|---|---|"]
        for m in metrics:
            lines.append(f"| {m.get('metric') or m.get('name')} | {m.get('value')} | {m.get('unit', '')} | "
                         f"{m.get('target_value', m.get('threshold', ''))} |")
        lines.append("")
    lines.append(f"Screenshots and images are local only, under {run} (git-ignored).")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    a = sys.argv[1:] if argv is None else argv
    metrics_path = None
    if "--metrics" in a:
        i = a.index("--metrics")
        metrics_path = Path(a[i + 1])
        a = a[:i] + a[i + 2:]
    run, scenarios = Path(a[0]), a[1:]
    results = {s: _load(run / s / "summary.json").get("result", "not run") for s in scenarios}
    metrics = _load_list(metrics_path) if metrics_path else None
    (run / "summary.md").write_text(render(run, scenarios, results, metrics))
    return 0


def _load_list(p: Path) -> list[dict]:
    try:
        v = json.loads(p.read_text())
    except (OSError, ValueError):
        return []
    return v if isinstance(v, list) else []


if __name__ == "__main__":
    sys.exit(main())
