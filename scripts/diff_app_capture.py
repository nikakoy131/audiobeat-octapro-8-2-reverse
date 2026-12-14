#!/usr/bin/env python3
"""Differential check: vendor-app packets (uhid shim log) vs octapro builders.

Reads a log written by scripts/uhid_shim.py (lines "    req: e0 a2 ..."),
decodes each OUT packet's intent (channel, value, ...), rebuilds it with the
matching `octapro.protocol.packet` builder and diffs the two byte-for-byte.

Every packet lands in one of:
  MATCH        builder output == app packet over the meaningful region
  MATCH*       meaningful region equal; bytes past the checksum differ
               (stale app buffer data the device ignores)
  MISMATCH     a byte the checksum covers differs -> builder bug (or a
               value-encoding difference worth looking at)
  NO-BUILDER   we have no builder for this packet shape -> coverage gap

Usage:
    uv run python scripts/diff_app_capture.py path/to/uhid_shim.log [-v]
"""
from __future__ import annotations

import argparse
import struct
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from octapro.protocol import packet as P
from octapro.protocol.constants import EQ_RESET_ALL

Builder = Callable[[], bytearray]


def _f(pkt: bytes, off: int = 7) -> float:
    return float(struct.unpack_from("<f", pkt, off)[0])


def _ch(pkt: bytes) -> int:
    return pkt[5]


def decode(pkt: bytes) -> tuple[str, Builder, int] | None:
    """Return (description, rebuild-thunk, meaningful_len) or None.

    meaningful_len = number of leading bytes the device actually interprets
    (through the checksum); bytes past it are compared only informationally.
    """
    cmd, addr_lo, addr_hi, b6, b7 = pkt[2], pkt[4], pkt[5], pkt[6], pkt[7]
    ch = _ch(pkt)
    at_chan = addr_lo == 0xB7 and 1 <= addr_hi <= 10
    at_master = addr_lo == 0xB7 and addr_hi == 0

    if cmd == 0x04 and addr_lo == 0xB0 and addr_hi == 0:
        # CMD 0x04 register pokes carry NO checksum: the app only rewrites
        # bytes [0:8] of its reused send buffer, so byte[8] is whatever the
        # previous packet left there (0x94 at connect = READ CH0's checksum).
        reg = b6 | (b7 << 8)
        if reg == 0xA515:
            return "keepalive", P.build_keepalive, 8
        if reg == 0xA212:
            return "noise-gate get", P.build_noise_gate_get, 8
        return f"write_param reg 0x{reg:04x}", lambda: P.build_write_param(0x00B0, reg, pkt[8]), 8

    if cmd == 0x05:
        if addr_lo == 0xB0 and addr_hi == 0 and b6 == 0x04 and b7 <= 10:
            return f"read block CH{b7}", lambda: P.build_read_channel(b7), 9
        if at_master and b6 == 0x03 and b7 == 0x11:
            return "session open", P.build_session_open, 9
        if at_master and b6 == 0x0D:
            return f"master mute={b7}", lambda: P.build_mute(0, bool(b7)), 9
        if at_chan and b6 == 0x01:
            return f"CH{ch} mute={b7}", lambda: P.build_mute(ch, bool(b7)), 9
        if at_chan and b6 == 0x02:
            return f"CH{ch} phase={b7}", lambda: P.build_phase(ch, bool(b7)), 9
        if at_chan and b6 == 0x07:
            return f"CH{ch} eq-pass={b7}", lambda: P.build_eq_pass(ch, bool(b7)), 9
        if at_master and b6 == 0x07:
            who = "ALL" if b7 == EQ_RESET_ALL else f"CH{b7}"
            return f"eq-reset {who}", lambda: P.build_eq_reset(b7), 9
        if at_chan and b6 == 0x30:
            return f"CH{ch} speaker-type={b7}", lambda: P.build_speaker_type(ch, b7), 9
        if at_master and b6 == 0x26:
            return f"source low={b7}", lambda: P.build_source_low(b7), 9
        if at_master and b6 == 0x0E:
            return f"source high={b7}", lambda: P.build_source_high(b7), 9
        if at_master and b6 == 0x29:
            return f"noise-gate on={b7}", lambda: P.build_noise_gate_onoff(bool(b7)), 9
        if at_master and b6 == 0x70:
            return f"sensitivity={b7}", lambda: P.build_sensitivity(b7), 9
        if at_master and b6 == 0x0B:
            return f"delay-unit={b7}", lambda: P.build_delay_unit(b7), 9
        if at_master and b6 == 0x01:
            # FACTORY RESET (b7=0xcc) — intentionally has NO builder
            return None
        return None

    if cmd == 0x08:
        v = _f(pkt)
        if at_master and b6 == 0x0C:
            return f"master vol {v:+.3f} dB", lambda: P.build_write_master_volume(v), 12
        if at_chan and b6 == 0x03:
            return f"CH{ch} gain {v:+.3f} dB", lambda: P.build_channel_gain(ch, v), 12
        if at_chan and b6 == 0x04:
            return f"CH{ch} delay {v:.4f} ms", lambda: P.build_channel_delay(ch, v), 12
        if at_master and b6 == 0x12:
            return f"noise-gate set {v:+.1f}", lambda: P.build_noise_gate_set(v), 12
        if at_master and b6 == 0x06:
            slot, save = b7 & 0x7F, bool(b7 & 0x80)
            build = P.build_preset_save if save else P.build_preset_recall
            # byte[8:11] are stale app bytes the app still checksums, and [12]
            # is stale too: compare [0:8] and check the app's checksum separately
            return f"preset {'save' if save else 'recall'} M{slot}", lambda: build(slot), -1
        return None

    if cmd == 0x0A and at_chan:
        v = _f(pkt)
        if b6 in (0x05, 0x06):
            kind = "hpf" if b6 == 0x05 else "lpf"
            slope = (pkt[11] + 1) * 6
            build = P.build_hpf if b6 == 0x05 else P.build_lpf
            return (
                f"CH{ch} {kind} {v:g} Hz {slope} dB/oct type={pkt[12]}",
                lambda: build(ch, v, slope, pkt[12]),
                14,
            )
        if 0x08 <= b6 <= 0x26:
            band = b6 - 0x07
            gain = (pkt[11] - 0x78) / 10.0
            q = pkt[12] / 10.0
            return (
                f"CH{ch} EQ b{band} {v:g} Hz {gain:+.1f} dB Q{q:.1f}",
                lambda: P.build_eq_band(ch, band, gain_db=gain, freq_hz=v, q=q),
                14,
            )
        return None

    if cmd == 0x20 and at_chan:
        # read-modify-write: the row is the device's own; check layout+checksum
        row = bytes(pkt[6:35])
        lv = {k: v for k, v in P.routing_levels(row).items() if v}
        return f"CH{ch} routing {lv}", lambda: P.build_routing_row(ch, row, {}), 36

    if cmd == 0x1C and at_master and b6 in (0x21, 0x28):
        masks = [pkt[7 + 2 * i] | (pkt[8 + 2 * i] << 8) for i in range(12)]
        groups = [
            [c + 1 for c in range(12) if m >> c & 1]
            for i, m in enumerate(masks) if m & ~(1 << i)
        ]
        if b6 == 0x28:
            on = groups == [[7, 8]]
            return f"bridge={int(on)}", lambda: P.build_bridge(on), 32
        leaders = [i + 1 for i, m in enumerate(masks) if m & ~(1 << i)]  # entry holding a mask
        return f"link groups={groups} leaders={leaders}", lambda: P.build_link(groups, leaders), 32

    if cmd == 0x2C and at_master and b6 == 0xC0:
        gains = [round(_f(pkt, 7 + 4 * i), 6) for i in range(10)]
        return "all gains " + ", ".join(f"{g:g}" for g in gains), lambda: P.build_gain_vector(
            [struct.unpack_from("<f", pkt, 7 + 4 * i)[0] for i in range(10)]), 48

    return None


def _diff(a: bytes, b: bytes, idx: range | list[int]) -> list[int]:
    return [i for i in idx if a[i] != b[i]]


def classify(pkt: bytes) -> tuple[str, str, list[int]]:
    """Classify one packet: (status, description, differing meaningful byte offsets).

    status is MATCH, MATCH*, MISMATCH, NO-BUILDER or BUILDER-REJECTS (same meanings
    as in the module docstring; the last one means a builder refused the app's value).
    """
    d = decode(pkt)
    if d is None:
        return "NO-BUILDER", f"cmd=0x{pkt[2]:02x} addr={pkt[4]:02x}{pkt[5]:02x} b6=0x{pkt[6]:02x}", []
    desc, thunk, mlen = d
    try:
        ours = bytes(thunk())
    except Exception as e:
        return "BUILDER-REJECTS", f"{desc}: {e!r}", []
    core = list(range(0, 8)) if mlen == -1 else list(range(mlen))
    bad = _diff(pkt, ours, core)
    if bad:
        return "MISMATCH", desc, bad
    extra = _diff(pkt, ours, [i for i in range(256) if i not in core])
    return ("MATCH*" if extra else "MATCH"), desc, []


def load_packets(log: Path) -> list[bytes | str]:
    """Packets (bytes) interleaved with '### action' marker lines (str)."""
    out: list[bytes | str] = []
    for line in log.read_text(errors="replace").splitlines():
        s = line.strip()
        if s.startswith("###"):
            out.append(s)
        elif s.startswith("req:"):
            raw = bytes.fromhex(s[4:].replace(" ", ""))
            out.append(raw.ljust(256, b"\x00"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("log", type=Path)
    ap.add_argument("-v", "--verbose", action="store_true", help="print every packet")
    args = ap.parse_args()

    stats: Counter[str] = Counter()
    seen_gaps: Counter[str] = Counter()
    for n, pkt in enumerate(load_packets(args.log)):
        if isinstance(pkt, str):
            print(pkt)
            continue
        d = decode(pkt)
        if d is None:
            key = f"cmd=0x{pkt[2]:02x} addr={pkt[4]:02x}{pkt[5]:02x} b6=0x{pkt[6]:02x}"
            seen_gaps[key] += 1
            stats["NO-BUILDER"] += 1
            if args.verbose or seen_gaps[key] == 1:
                print(f"#{n:04d} NO-BUILDER {key}\n       app: {pkt[:40].hex(' ')}")
            continue
        desc, thunk, mlen = d
        try:
            ours = bytes(thunk())
        except Exception as e:  # builder refused a value the app sends
            stats["BUILDER-REJECTS"] += 1
            print(f"#{n:04d} BUILDER-REJECTS {desc}: {e!r}\n       app: {pkt[:40].hex(' ')}")
            continue
        if mlen == -1:  # preset: semantic bytes [0:8]; app checksum checked below
            core = list(range(0, 8))
            if pkt[11] != (sum(pkt[4:11]) - 0x20) & 0xFF:
                print(f"#{n:04d} note: app preset packet has a bad checksum")
        else:
            core = list(range(mlen))
        bad = _diff(pkt, ours, core)
        extra = _diff(pkt, ours, [i for i in range(256) if i not in core])
        if bad:
            stats["MISMATCH"] += 1
            print(f"#{n:04d} MISMATCH {desc}  bytes {bad}")
            print(f"       app : {pkt[:max(40, max(bad) + 1)].hex(' ')}")
            print(f"       ours: {ours[:max(40, max(bad) + 1)].hex(' ')}")
        elif extra:
            stats["MATCH*"] += 1
            if args.verbose:
                print(f"#{n:04d} MATCH* {desc}  (trailing bytes differ at {extra[:8]})")
        else:
            stats["MATCH"] += 1
            if args.verbose:
                print(f"#{n:04d} MATCH  {desc}")

    print("\nsummary:", dict(stats))
    if seen_gaps:
        print("packet shapes with no builder:")
        for k, c in seen_gaps.most_common():
            print(f"  {c:5d}  {k}")
    return 1 if stats["MISMATCH"] or stats["BUILDER-REJECTS"] else 0


if __name__ == "__main__":
    sys.exit(main())
