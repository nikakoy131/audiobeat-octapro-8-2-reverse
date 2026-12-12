"""Offline tests for app/vm/delaymap.py (shim log -> car marker/channel map and inch factor)."""

import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import delaymap  # noqa: E402

sys.path.insert(0, str(ROOT / "src"))
from octapro.protocol.packet import build_channel_delay  # noqa: E402


def entry(pkt: bytes) -> str:
    return (f"[14:28:22.110] OUTPUT rtype=1 size=257 cmd=0x{pkt[2]:02x} addr=0x{pkt[5]:02x}"
            f"{pkt[4]:02x} [x]\n    req: {' '.join(f'{b:02x}' for b in pkt)}\n")


def log() -> str:
    out = "### app window\n"
    for k, ch in ((1, 1), (2, 3), (3, 2)):
        out += f"### marker {k}\n" + entry(bytes(build_channel_delay(ch, k / 10)))
    out += "### inch\n" + entry(bytes(build_channel_delay(1, 2.54 / 34.0)))
    out += "### done\n"
    return out


def test_marker_to_channel_and_ms():
    r = delaymap.parse(log())
    assert r["markers"] == {1: {"ch": 1, "ms": 0.1}, 2: {"ch": 3, "ms": 0.2},
                            3: {"ch": 2, "ms": 0.3}}


def test_inch_factor_is_inverse_of_ms_for_one_inch():
    r = delaymap.parse(log())
    assert abs(r["inch_per_ms"] - 34.0 / 2.54) < 0.01


def test_non_delay_packets_ignored():
    pkt = bytearray(256)
    pkt[:8] = bytes([0xE0, 0xA2, 0x08, 0x00, 0xB7, 0x01, 0x03, 0x00])
    pkt[7:11] = struct.pack("<f", -5.0)  # a gain write (sub 0x03) must not count
    text = "### marker 1\n" + entry(bytes(pkt))
    assert delaymap.parse(text)["markers"] == {}
