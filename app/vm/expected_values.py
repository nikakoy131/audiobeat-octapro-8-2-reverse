#!/usr/bin/env python3
"""Texts the main window must show for the emulator's seed state (runs on the HOST).

The seed state is the fake-device fixture (generated from docs/replay_table.json, the same table
the uhid shim serves); it is decoded with the project's own parsers and formatted like the web UI
(app/tauri/src/format.ts, research.md C11). The scenario compares these texts with the `values` of
the app's layout dump.

CLI: expected_values.py [--compare layout-dump.json]   (prints JSON, or the differences)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

SPEAKERS = {1: "HF", 2: "MF", 3: "LF", 4: "MHF", 5: "MLF", 6: "FF"}
TYPES = {"lr": "Link", "bessel": "Bessel", "butterworth": "Butter"}
LOW_SOURCES = {0: "High Level", 1: "Low Level", 2: "Opt", 3: "USB"}


def fixed(v: float, digits: int) -> str:
    s = f"{v:.{digits}f}"
    return f"{0.0:.{digits}f}" if float(s) == 0 else s


def fmt_gain(db: float) -> str:
    return "OFF" if db <= -60 else fixed(db, 1)


def fmt_master(db: float) -> str:
    return "OFF" if db <= -60 else f"{fixed(db, 1)}dB"


def fmt_filter_freq(hz: float, kind: str) -> str:
    if (kind == "hpf" and hz <= 20) or (kind == "lpf" and hz >= 20600):
        return "OFF"
    return f"{fixed(hz, 1)}Hz"


def fmt_eq_freq(hz: float) -> str:
    return fixed(hz, 1) if hz < 1000 else str(round(hz))


def fmt_delay_ms(ms: float) -> str:
    return fixed(ms, 3)


def expected_values(selected_ch: int = 1) -> dict[str, str]:
    """Value id -> displayed text for a freshly connected window (CH `selected_ch` selected)."""
    from octapro.engine import serialize
    from octapro.protocol import packet as P
    from octapro.protocol.channel import parse_channel_block, parse_master_block
    from octapro.transport.fake import FakeTransport

    out: dict[str, str] = {}
    with FakeTransport() as t:
        def block(ch: int) -> bytes:
            ip = P.InPacket(t.transact(bytes(P.build_read_channel(ch))))
            return ip.data[: ip.data_len]

        master = parse_master_block(block(0))
        out["main_box"] = fmt_master(round(master.volume_db, 3))
        out["lo_select"] = LOW_SOURCES[P.parse_keepalive_source(t.transact(bytes(P.build_keepalive())))]
        for ch in range(1, 11):
            st = serialize.channel_state(parse_channel_block(block(ch), ch), ch)
            out[f"gain_box_{ch}"] = fmt_gain(st["gain_db"])
            out[f"phase_{ch}"] = "180°" if st["phase_inverted"] else "0°"
            out[f"spk_{ch}"] = SPEAKERS[st["speaker_type"]]
            out[f"delay_{ch}"] = fmt_delay_ms(st["delay_ms"])
            if ch != selected_ch:
                continue
            for kind in ("hpf", "lpf"):
                x = st[kind]
                out[f"{kind}_type"] = TYPES[x["type"]]
                out[f"{kind}_slope"] = f"{x['slope_db_oct']}dB"
                out[f"{kind}_freq_box"] = fmt_filter_freq(x["freq_hz"], kind)
            for b in st["eq"]:
                n = b["band"]
                out[f"num_{n}"] = f"{n:02d}"
                out[f"q_{n}"] = fixed(b["q"], 1)
                out[f"gain_{n}"] = fixed(b["gain_db"], 1)
                out[f"freq_{n}"] = fmt_eq_freq(b["freq_hz"])
    return out


def compare(dump_values: dict[str, str], expected: dict[str, str]) -> list[str]:
    """Differences (empty = equal); every expected id must be present in the dump."""
    bad = []
    for k, want in expected.items():
        got = dump_values.get(k)
        if got is None:
            bad.append(f"{k}: missing (expected {want!r})")
        elif got.strip() != want:
            bad.append(f"{k}: {got.strip()!r} != {want!r}")
    return bad


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--compare", help="layout-dump.json to compare with")
    a = ap.parse_args(argv)
    exp = expected_values()
    if not a.compare:
        print(json.dumps(exp, indent=1, ensure_ascii=False))
        return 0
    dump: dict[str, Any] = json.loads(Path(a.compare).read_text())
    diffs = compare(dump.get("values", {}), exp)
    print("\n".join(diffs) if diffs else f"values: {len(exp)} ids equal")
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
