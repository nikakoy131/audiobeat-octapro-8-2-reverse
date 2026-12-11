#!/usr/bin/env python3
"""Turn the shim log of the ref-delay-map scenario into the car marker -> channel mapping.

The scenario writes `### marker <k>` before typing a value into marker k's field of the original
app, and `### inch` before typing 1 into marker 1 with the IN unit ticked. A delay write is
CMD 0x08, sub byte 0x04 at the channel address (float32 ms at [7:11]).

CLI: delaymap.py <shim.log> [--out delay-map.json]   (prints the JSON)
"""
from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from pathlib import Path

_MARK = re.compile(r"^### (marker (\d+)|inch)\s*$")


def _packets(text: str):
    section = None
    for line in text.splitlines():
        m = _MARK.match(line)
        if m:
            section = int(m.group(2)) if m.group(2) else "inch"
            continue
        if line.startswith("###"):
            section = None
            continue
        s = line.strip()
        if s.startswith("req:") and section is not None:
            raw = bytes.fromhex(s[4:].replace(" ", ""))
            yield section, raw


def parse(text: str) -> dict:
    markers: dict[int, dict] = {}
    inch_ms: float | None = None
    for section, p in _packets(text):
        if len(p) < 12 or p[2] != 0x08 or p[6] != 0x04 or p[4] != 0xB7:
            continue
        ch = p[5]
        ms = round(struct.unpack("<f", p[7:11])[0], 6)
        if section == "inch":
            inch_ms = ms
        else:
            markers[section] = {"ch": ch, "ms": ms}
    out: dict = {"markers": markers}
    if inch_ms:
        out["inch_per_ms"] = round(1.0 / inch_ms, 4)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("log")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    res = parse(Path(a.log).read_text())
    text = json.dumps(res, indent=1)
    if a.out:
        Path(a.out).write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
