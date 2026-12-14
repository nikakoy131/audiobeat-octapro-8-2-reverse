"""Stateful, device-free model of the amplifier (shared by the `fake` transport and the shim).

`AmpState` holds the 256-byte READ_BLOCK responses for CH0 (master) and CH1..10, the keepalive
echo and a few internal flags, and applies every OUT write the `packet` builders produce so the
next read-back reflects it. Both `octapro.transport.fake.FakeTransport` and
`scripts/uhid_shim.py` (the uhid amp emulator used in the QEMU VM) use this one model, so the
two cannot drift. Pure stdlib + `octapro.protocol`; no device, no I/O.

What the real amp reads back (and so what a read shows here):
  CH1..10 block: routing row [0:29], mute [29], phase [30], gain, delay, HPF/LPF, speaker
  type, 31 EQ bands. CH0 block: active preset slot [7], master volume [9:13], noise gate
  threshold [27:31]. Keepalive echo: input source [11] and the current source's volume.
Writes that the real protocol does NOT report back (EQ bypass, master mute, high source,
link/bridge groups, delay unit, input sensitivity, noise-gate on/off) are kept in
`AmpState.internal`, for tests only; no read path exposes them, like the hardware.

Documented choices for the dangerous cases:
  * CMD 0x0a addressed to CH0 does what the real amp does: it switches the input source to
    high level; the payload is ignored and no block changes.
  * Factory reset (CMD 0x05 @ 0x00b7, selector 0x01, byte[7]=0xcc) restores the seed state
    (the captured replay table: blocks, keepalive, presets M1..M6, internal flags) and is
    reported in the effects; it is not refused.
  * EQ reset flattens only the band gains (what PROTOCOL.md documents); freq/Q are kept.
  * Preset slots are seeded with the seed state (the factory content of a real amp is unknown);
    save/recall snapshot the CH1..10 blocks (not the per-source master volume) and set the
    active-slot byte [7] of the CH0 block.
  * Channel block trailer byte [239] and master trailer [134] are recomputed after every change
    with the additive rules fitted to all 11 captured blocks (tests prove the rule reproduces
    every captured trailer).
"""

import importlib.resources
import json
import struct
from dataclasses import dataclass, field
from typing import Any

HDR = 8  # block data starts at byte 8 of a 256-byte IN packet
NUM_CHANNELS = 10
# data-relative layout (see protocol/channel.py)
_MUTE, _PHASE, _GAIN, _DELAY = 29, 30, 31, 35
_HPF, _LPF = 39, 45
_SPEAKER, _EQ, _EQ_STRIDE, _EQ_BANDS = 52, 53, 6, 31
_ROUTING_LEN = 29
_M_PRESET, _M_VOL, _M_GATE = 7, 9, 27
_CH_TRAILER, _CH_SUM_END, _CH_CONST = 247, 247, 138  # absolute response indices
_M_TRAILER, _M_CONST = 142, 0xB8
_KA_SRC, _KA_VOL, _KA_CSUM = 11, 12, 16
_FLAT_GAIN_BYTE = 0x78
_SOURCE_NAMES = {0: "high level", 1: "low level", 2: "opt", 3: "USB audio"}


def load_fixture() -> dict[str, Any]:
    res = importlib.resources.files("octapro.transport").joinpath("fake_device.json")
    data: dict[str, Any] = json.loads(res.read_text())
    return data


@dataclass
class Internal:
    """State the amp accepts but does not report on read (tests only)."""

    eq_bypass: dict[int, bool] = field(default_factory=dict)
    master_mute: bool = False
    high_source: int = 0
    delay_unit: int = 0
    sensitivity: int = 1
    noise_gate_on: bool = True
    link_table: list[int] = field(default_factory=lambda: [1 << i for i in range(12)])
    bridge_table: list[int] = field(default_factory=lambda: [1 << i for i in range(12)])


class AmpState:
    def __init__(self, blocks: dict[int, bytes], keepalive: bytes) -> None:
        if sorted(blocks) != list(range(NUM_CHANNELS + 1)):
            raise ValueError("need READ_BLOCK responses for CH0..CH10")
        self._seed_blocks = {ch: bytes(b) for ch, b in blocks.items()}
        self._seed_keepalive = bytes(keepalive)
        self.reset()

    # -- construction ---------------------------------------------------------------

    @classmethod
    def from_fixture(cls, fx: dict[str, Any]) -> "AmpState":
        blocks = {int(k): bytes.fromhex(v) for k, v in fx["read_blocks"].items()}
        return cls(blocks, bytes.fromhex(fx["keepalive"]))

    @classmethod
    def from_replay_table(cls, by_sig: dict[str, bytes]) -> "AmpState":
        blocks = {ch: by_sig[f"05:00b0:{ch:02x}04"] for ch in range(NUM_CHANNELS + 1)}
        return cls(blocks, by_sig["04:00b0:a515"])

    def reset(self) -> None:
        """Back to the seed (captured) state, presets included."""
        self._blocks = {ch: bytearray(b) for ch, b in self._seed_blocks.items()}
        self._ka = bytearray(self._seed_keepalive)
        vol = self._ka[_KA_VOL : _KA_VOL + 4]
        self._source_vol = {s: bytes(vol) for s in range(4)}
        self._presets = {s: self._snapshot() for s in range(1, 7)}
        self.internal = Internal()

    def _snapshot(self) -> dict[int, bytes]:
        return {ch: bytes(self._blocks[ch]) for ch in range(1, NUM_CHANNELS + 1)}

    # -- reads ----------------------------------------------------------------------

    def serve(self, pkt: bytes) -> bytes | None:
        """Response for a READ_BLOCK or the keepalive; None for any other packet."""
        if len(pkt) < 8 or pkt[0:2] != b"\xe0\xa2":
            return None
        addr, sub = pkt[4] | (pkt[5] << 8), pkt[6] | (pkt[7] << 8)
        if pkt[2] == 0x04 and addr == 0x00B0 and sub == 0xA515:
            return bytes(self._ka)
        if pkt[2] == 0x05 and addr == 0x00B0 and (sub & 0xFF) == 0x04 and (sub >> 8) <= 10:
            return bytes(self._blocks[sub >> 8])
        return None

    # -- writes ---------------------------------------------------------------------

    def apply(self, pkt: bytes) -> list[str]:
        """Apply one OUT packet; returns descriptions of the effects ([] if ignored)."""
        if len(pkt) < 13 or pkt[0:2] != b"\xe0\xa2":
            return []
        cmd, addr = pkt[2], pkt[4] | (pkt[5] << 8)
        ch = pkt[5]
        if pkt[4] != 0xB7 or ch > NUM_CHANNELS:
            return []
        if cmd == 0x0A:
            return self._write_dsp(ch, pkt)
        if cmd == 0x08:
            return self._float_write(ch, pkt)
        if cmd == 0x05 and addr:
            return self._cmd05(ch, pkt)
        if cmd == 0x20 and ch >= 1 and len(pkt) >= 36:
            self._blocks[ch][HDR : HDR + _ROUTING_LEN] = pkt[6 : 6 + _ROUTING_LEN]
            self._refresh_trailer(ch)
            return [f"CH{ch} routing row"]
        if cmd == 0x2C and ch == 0 and pkt[6] == 0xC0 and len(pkt) >= 48:
            for c in range(1, NUM_CHANNELS + 1):
                self._put(c, _GAIN, pkt[7 + 4 * (c - 1) : 11 + 4 * (c - 1)])
            return ["all channel gains (CMD 0x2c)"]
        if cmd == 0x1C and ch == 0 and len(pkt) >= 32:
            return self._group_table(pkt)
        return []

    def _put(self, ch: int, off: int, data: bytes) -> None:
        self._blocks[ch][HDR + off : HDR + off + len(data)] = data
        self._refresh_trailer(ch)

    def _write_dsp(self, ch: int, p: bytes) -> list[str]:
        if ch == 0:
            self._set_source(0)  # what the real amp does; payload ignored
            return ["CMD 0x0a to CH0: input source forced to high level (payload ignored)"]
        sub = p[6]
        if 0x08 <= sub <= 0x26:
            band = sub - 0x08
            self._put(ch, _EQ + band * _EQ_STRIDE, p[7:13])
            return [f"CH{ch} EQ band {band + 1}"]
        if sub in (0x05, 0x06):
            self._put(ch, _HPF if sub == 0x05 else _LPF, p[7:13])
            return [f"CH{ch} {'HPF' if sub == 0x05 else 'LPF'}"]
        return []

    def _float_write(self, ch: int, p: bytes) -> list[str]:
        sub = p[6]
        if ch == 0:
            if sub == 0x0C:
                self._set_volume(p[7:11])
                return ["master volume"]
            if sub == 0x12:
                self._put(0, _M_GATE, p[7:11])
                return ["noise gate threshold"]
            if sub == 0x06 and 1 <= (p[7] & 0x7F) <= 6:
                return self._preset(p[7])
            return []
        if sub == 0x03:
            self._put(ch, _GAIN, p[7:11])
            return [f"CH{ch} fader"]
        if sub == 0x04:
            self._put(ch, _DELAY, p[7:11])
            return [f"CH{ch} delay"]
        return []

    def _cmd05(self, ch: int, p: bytes) -> list[str]:
        sel, v = p[6], p[7]
        if p[6] | (p[7] << 8) == 0x1103:  # session open
            return []
        if ch >= 1:
            if sel in (0x01, 0x02) and v in (0, 1):
                self._put(ch, _MUTE if sel == 0x01 else _PHASE, bytes([v]))
                return [f"CH{ch} {'mute' if sel == 0x01 else 'phase'}"]
            if sel == 0x07 and v in (0, 1):
                self.internal.eq_bypass[ch] = bool(v)
                return [f"CH{ch} EQ pass (not read back)"]
            if sel == 0x30 and 1 <= v <= 6:
                self._put(ch, _SPEAKER, bytes([v]))
                return [f"CH{ch} speaker type"]
            return []
        i = self.internal
        if sel == 0x01 and v == 0xCC:
            self.reset()
            return ["factory reset: seed state restored"]
        if sel == 0x07 and (1 <= v <= NUM_CHANNELS or v == 0xFF):
            for c in range(1, NUM_CHANNELS + 1) if v == 0xFF else [v]:
                for b in range(_EQ_BANDS):
                    self._put(c, _EQ + b * _EQ_STRIDE + 4, bytes([_FLAT_GAIN_BYTE]))
            return ["EQ reset " + ("all" if v == 0xFF else f"CH{v}")]
        if sel == 0x0D and v in (0, 1):
            i.master_mute = bool(v)
            return ["master mute (not read back)"]
        if sel == 0x26 and 0 <= v <= 3:
            self._set_source(v)
            return [f"input source {_SOURCE_NAMES[v]}"]
        if sel == 0x0E and v in (0, 1):
            i.high_source = v
            return ["high source (not read back)"]
        if sel == 0x70 and 0 <= v <= 2:
            i.sensitivity = v
            return ["input sensitivity (not read back)"]
        if sel == 0x0B and 0 <= v <= 2:
            i.delay_unit = v
            return ["delay unit (not read back)"]
        if sel == 0x29 and v in (0, 1):
            i.noise_gate_on = bool(v)
            return ["noise gate on/off (not read back)"]
        return []

    def _group_table(self, p: bytes) -> list[str]:
        table = [struct.unpack_from("<H", p, 7 + 2 * n)[0] for n in range(12)]
        if p[6] == 0x28:
            self.internal.bridge_table = table
            return ["bridge table (not read back)"]
        if p[6] == 0x21:
            self.internal.link_table = table
            return ["link table (not read back)"]
        return []

    def _preset(self, byte7: int) -> list[str]:
        slot = byte7 & 0x7F
        if byte7 & 0x80:
            self._presets[slot] = self._snapshot()
            verb = "saved"
        else:
            for ch, blk in self._presets[slot].items():
                self._blocks[ch][:] = blk
            verb = "recalled"
        self._blocks[0][HDR + _M_PRESET] = slot
        for ch in range(NUM_CHANNELS + 1):
            self._refresh_trailer(ch)
        return [f"preset M{slot} {verb}"]

    # -- master volume / source (keepalive echo) -----------------------------------------

    def _set_volume(self, f4: bytes) -> None:
        self._source_vol[self._ka[_KA_SRC]] = bytes(f4)
        self._publish_volume()

    def _set_source(self, src: int) -> None:
        self._ka[_KA_SRC] = src
        self._publish_volume()

    def _publish_volume(self) -> None:
        f4 = self._source_vol[self._ka[_KA_SRC]]
        self._ka[_KA_VOL : _KA_VOL + 4] = f4
        self._ka[_KA_CSUM] = (sum(self._ka[8:_KA_CSUM]) - 0x70) & 0xFF
        self._blocks[0][HDR + _M_VOL : HDR + _M_VOL + 4] = f4
        self._refresh_trailer(0)

    # -- checksum-like trailer ------------------------------------------------------------

    def _refresh_trailer(self, ch: int) -> None:
        b = self._blocks[ch]
        if ch == 0:
            b[_M_TRAILER] = (sum(b[0:_M_TRAILER]) - _M_CONST) & 0xFF
        else:
            b[_CH_TRAILER] = (sum(b[0:_CH_SUM_END]) - _CH_CONST) & 0xFF
