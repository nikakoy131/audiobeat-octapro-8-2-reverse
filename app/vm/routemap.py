#!/usr/bin/env python3
"""routemap.py <shim.log> [out.json]: ref-dialogs log -> route-map.json (data-model.md RouteMap).

Marker labels written by the ref-dialogs scenario:
  in:<source>:<value>   an IN-n cell typed with a distinct value while that low source was active
  matrix-rst            the click on the matrix RST button
  matrix-rst-dialog     a dialog opened after the matrix RST click (screenshot note)
  eq-rst                the click on the EQ RST button (a missing write after it = a dialog)
Pure stdlib; output only under app/vm/out/.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import packetcheck  # noqa: E402

SOURCES = ("high_level", "low_level", "optical", "usb_audio")
HL_RANGE = range(7, 13)    # HL-1..6 in the CMD 0x20 row
LL_RANGE = range(15, 21)   # LL-1..6


def _groups(text: str) -> list[tuple[str, list[bytes]]]:
    out: list[tuple[str, list[bytes]]] = []
    for e in packetcheck.parse_log(text):
        if e["kind"] == "marker":
            out.append((e["label"], []))
        elif out:
            out[-1][1].append(e["pkt"])
    return out


def _bank(pkts: list[bytes], value: int) -> str | None:
    want = 0x80 + value
    for p in pkts:
        if p[2] != 0x20:
            continue
        if any(p[i] == want for i in HL_RANGE):
            return "HL"
        if any(p[i] == want for i in LL_RANGE):
            return "LL"
    return None


def build_route_map(text: str) -> dict[str, Any]:
    groups = _groups(text)
    in_bank: dict[str, str | None] = {s: None for s in SOURCES}
    rst: dict[str, Any] = {"dialog": False, "packets": []}
    eq_dialog = False
    for label, pkts in groups:
        parts = label.split(":")
        if parts[0] == "in" and len(parts) == 3 and parts[1] in SOURCES and parts[2].isdigit():
            in_bank[parts[1]] = _bank(pkts, int(parts[2]))
        elif label == "matrix-rst":
            rst["packets"] += [p.hex() for p in pkts if p[2] == 0x20]
        elif label == "matrix-rst-dialog":
            rst["dialog"] = True
        elif label == "eq-rst":
            eq_dialog = not any(p[2] == 0x05 and p[6] == 0x07 and p[4:6] == b"\xb7\x00"
                                for p in pkts)
    return {"in_bank": in_bank, "rst": rst, "eq_rst_dialog": eq_dialog}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print("usage: routemap.py <shim.log> [out.json]", file=sys.stderr)
        return 2
    src = Path(args[0])
    out = Path(args[1]) if len(args) > 1 else src.with_name("route-map.json")
    data = build_route_map(src.read_text(errors="replace"))
    out.write_text(json.dumps(data, indent=2) + "\n")
    print(json.dumps(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
