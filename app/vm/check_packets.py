#!/usr/bin/env python3
"""check_packets.py <run_dir> <expect.json>: packets.txt + packet_check in summary.json.

Exit 1 when a packet mismatches or an expectation fails.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import packetcheck  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]


def ref_dir(run: Path, baselines: list[str]) -> Path | None:
    """OCTAPRO_UI_REF, else the newest app/vm/out/ui-reference/<run_id>/ that holds the baselines."""
    import os

    layout = json.loads((ROOT / "app" / "shared" / "layout.json").read_text())
    names = [layout["fidelity"]["baselines"][b] for b in baselines]
    env = os.environ.get("OCTAPRO_UI_REF")
    cands = [Path(env)] if env else sorted((run.parents[1] / "ui-reference").glob("*"), reverse=True)
    for c in cands:
        if all((c / n).exists() for n in names):
            return c
    return None


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("usage: check_packets.py <run_dir> <expect.json>", file=sys.stderr)
        return 2
    run, expect_path = Path(args[0]), Path(args[1])
    expect = json.loads(expect_path.read_text())
    src = run / ("engine-link.log" if expect.get("source") == "engine-link-log" else "shim.log")
    res = packetcheck.analyse(src.read_text(errors="replace") if src.exists() else "", expect,
                              run_dir=run)
    out = list(res["lines"])
    out.append("")
    out += [f"{'OK  ' if e['ok'] else 'FAIL'} {e['name']}: {e['detail']}" for e in res["expectations"]]
    if isinstance(expect.get("dump_values"), list):  # feature 003: texts of named dumps
        diffs = []
        for item in expect["dump_values"]:
            dump = run / item["dump"]
            if not dump.exists():
                diffs.append(f"{item['dump']}: missing")
                continue
            got = json.loads(dump.read_text()).get("values", {})
            for k, want in item["values"].items():
                have = got.get(k)
                if have is None:
                    diffs.append(f"{item['dump']} {k}: missing (expected {want!r})")
                elif have.strip() != want:
                    diffs.append(f"{item['dump']} {k}: {have.strip()!r} != {want!r}")
        detail = "; ".join(diffs[:5]) or "all dialog texts equal"
        res["expectations"].append({"name": "dump_values", "ok": not diffs, "detail": detail})
        out.append(f"{'OK  ' if not diffs else 'FAIL'} dump_values: {detail}")
        res["ok"] = res["ok"] and not diffs
    elif "dump_values" in expect:  # window texts vs the emulator's seed state (expected_values.py)
        import expected_values

        names = expect["dump_values"].get("files") or [expect["dump_values"]["file"]]
        want = expected_values.expected_values()
        diffs = []
        for fname in names:
            dump = run / fname
            diffs += ([f"{fname}: {d}" for d in expected_values.compare(
                json.loads(dump.read_text()).get("values", {}), want)]
                if dump.exists() else [f"{fname}: missing"])
        res["expectations"].append({"name": "dump_values", "ok": not diffs,
                                    "detail": "; ".join(diffs[:5]) or "all window texts equal"})
        out.append(f"{'OK  ' if not diffs else 'FAIL'} dump_values: "
                   + ("; ".join(diffs[:5]) or "all window texts equal"))
        res["ok"] = res["ok"] and not diffs
    if "fidelity" in expect:  # our layout dump vs the original's reference rectangles + images
        import fidelity

        layout = ROOT / "app" / "shared" / "layout.json"
        refs = ref_dir(run, expect["fidelity"].get("baselines", ["connected"]))
        ok_all = True
        for item in expect["fidelity"]["items"]:
            shots = sorted(run.glob(f"*-{item['shot']}.png"))
            argv_f = ["--dump", str(run / item["dump"]), "--layout", str(layout),
                      "--baseline", item["baseline"], "--out", str(run / f"fidelity-{item['baseline']}")]
            if refs and shots:
                argv_f += ["--ref-dir", str(refs), "--ours", str(shots[0])]
            rc = fidelity.main(argv_f)
            ok_all = ok_all and rc == 0
            rep = json.loads((run / f"fidelity-{item['baseline']}" / "fidelity.json").read_text())
            detail = (f"{rep['result']}: {len(rep['failed'])} failed, max offset {rep['max_offset']} px"
                      + ("" if refs else " (no reference images: rectangles only)"))
            res["expectations"].append({"name": f"fidelity {item['baseline']}", "ok": rc == 0, "detail": detail})
            out.append(f"{'OK  ' if rc == 0 else 'FAIL'} fidelity {item['baseline']}: {detail}")
        res["ok"] = res["ok"] and ok_all
    out.append(f"summary: match={res['match']} match*={res['match_star']} "
               f"mismatch={res['mismatch']} no_builder={res['no_builder']} "
               f"-> {'PASS' if res['ok'] else 'FAIL'}")
    (run / "packets.txt").write_text("\n".join(out) + "\n")
    sp = run / "summary.json"
    summary = json.loads(sp.read_text()) if sp.exists() else {}
    summary["packet_check"] = packetcheck.to_packet_check(res)
    if not res["ok"]:
        summary["result"] = "fail"
    sp.write_text(json.dumps(summary, indent=2) + "\n")
    print(out[-1])
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
