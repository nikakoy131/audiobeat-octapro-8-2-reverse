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


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print("usage: check_packets.py <run_dir> <expect.json>", file=sys.stderr)
        return 2
    run, expect_path = Path(args[0]), Path(args[1])
    expect = json.loads(expect_path.read_text())
    res = packetcheck.analyse((run / "shim.log").read_text(errors="replace"), expect)
    out = list(res["lines"])
    out.append("")
    out += [f"{'OK  ' if e['ok'] else 'FAIL'} {e['name']}: {e['detail']}" for e in res["expectations"]]
    if "dump_values" in expect:  # window texts vs the emulator's seed state (expected_values.py)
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
