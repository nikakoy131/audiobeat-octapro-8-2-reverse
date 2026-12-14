#!/usr/bin/env python3
"""Fake the OctaPro's interface-4 HID device via Linux /dev/uhid, so the
vendor Windows app (under wine) connects to us instead of real hardware.

See docs/LINUX_UHID_SHIM_PLAN.md for the full plan and rationale. In short:
the real device's DSP interface has no USB endpoints (all traffic is HID
control transfers), and we want to capture the exact packet the app sends
when the user drags the Main-volume fader -- a write we've never seen and
don't want to guess at again by probing the live device.

This script:
  1. Creates a virtual HID device via UHID_CREATE2 with the real device's
     VID/PID and interface-4 report descriptor (docs/iface4_report_descriptor.bin).
  2. Replays known request/response pairs from docs/replay_table.json (built
     by scripts/build_replay_table.py from the real captures) so the app's
     handshake, keepalive, and channel readback all succeed and it reaches
     "Connected".
  3. STATEFUL by default: every write we understand (EQ, filters, faders, delay,
     mute/phase, speaker type, routing, EQ reset, source, master volume, preset
     save/recall, noise gate, ...) is applied to the shared amp model
     (src/octapro/transport/amp_state.py, the same one the `fake` transport
     uses), so READ_BLOCK and the keepalive echo reflect it. `--stateless`
     restores the old behaviour (static replay + master volume only). Anything we don't
     understand yet still gets a generic ack and is logged as UNMATCHED, so
     the log remains useful for decoding the next command (mute, EQ, source
     switch, ...).

Usage (needs root, or a udev rule granting access to /dev/uhid):
    sudo uv run python scripts/uhid_shim.py
    # in another terminal: run the app under wine, drag the Main fader,
    # then check .analysis/uhid_shim.log (or this terminal's stdout) for
    # UNMATCHED lines.

Ctrl-C sends UHID_DESTROY and exits cleanly.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import struct
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(REPO_ROOT / "src"))
from pair_pcap_requests_responses import MAGIC, classify_out  # noqa: E402
from octapro.transport.amp_state import AmpState  # noqa: E402

UHID_DEV = "/dev/uhid"
REPORT_DESCRIPTOR_PATH = REPO_ROOT / "docs" / "iface4_report_descriptor.bin"
REPLAY_TABLE_PATH = REPO_ROOT / "docs" / "replay_table.json"
LOG_PATH = REPO_ROOT / ".analysis" / "uhid_shim.log"

VID = 0x8888
PID = 0x1234
DEVICE_NAME = b"Car DSP AMP"
BUS_USB = 0x03

HID_MAX_DESCRIPTOR_SIZE = 4096
UHID_DATA_MAX = 4096

# Event-type enum, order fixed by `enum uhid_event_type` in <linux/uhid.h>.
(
    UHID_LEGACY_CREATE,
    UHID_DESTROY,
    UHID_START,
    UHID_STOP,
    UHID_OPEN,
    UHID_CLOSE,
    UHID_OUTPUT,
    UHID_LEGACY_OUTPUT_EV,
    UHID_LEGACY_INPUT,
    UHID_GET_REPORT,
    UHID_GET_REPORT_REPLY,
    UHID_CREATE2,
    UHID_INPUT2,
    UHID_SET_REPORT,
    UHID_SET_REPORT_REPLY,
) = range(15)

ACK_SHORT = bytes([0x02, 0x00, 0xEE, 0xBB]) + bytes(252)  # generic "ee bb" ack, 256B

# Windows/wine HID stacks prepend a report-ID byte (0x00, since our descriptor
# declares no report IDs) to every Set/GetOutputReport buffer. The real
# device -- and every signature in docs/replay_table.json, built from raw
# USB captures -- never has this prefix. Every request must be de-framed
# before matching, or every signature lookup silently misses.
KEEPALIVE_SIG = "04:00b0:a515"     # CMD 0x04 WRITE_PARAM keepalive echo
MASTER_READ_SIG = "05:00b0:0004"   # CMD 0x05 READ_BLOCK master/CH0
MASTER_VOLUME_ADDR = bytes([0xB7, 0x00])  # channel_addr(0), LE
MASTER_VOLUME_SUB_BYTE = 0x0C
CHANNEL_GAIN_SUB_BYTE = 0x03  # CMD 0x08 byte[6] for per-channel output fader
CHANNEL_DELAY_SUB_BYTE = 0x04  # CMD 0x08 byte[6] for per-channel time-align delay
MUTE_SUB_BYTE_MASTER = 0x0D   # CMD 0x05 byte[6] for master mute; byte[7]=1/0
MUTE_SUB_BYTE_CHANNEL = 0x01  # CMD 0x05 byte[6] for per-channel mute
PHASE_SUB_BYTE = 0x02         # CMD 0x05 byte[6] for per-channel phase invert
EQ_PASS_SUB_BYTE = 0x07       # CMD 0x05 byte[6] for per-channel EQ pass/bypass
SPEAKER_TYPE_SUB_BYTE = 0x30  # CMD 0x05 byte[6] for per-channel speaker type (byte[7]=1..6)
SOURCE_LOW_SUB_BYTE = 0x26    # CMD 0x05 byte[6] @ 0x00b7 low source (0=HL 1=LL 2=opt 3=USB-au)
SOURCE_HIGH_SUB_BYTE = 0x0E   # CMD 0x05 byte[6] @ 0x00b7 high source (0=BT 1=USB-disk)
BRIDGE_SUB_BYTE = 0x28        # CMD 0x1c byte[6] for CH7+CH8 bridge (state in byte[19])
EQ_BAND_SUB_MIN = 0x08        # CMD 0x0a byte[6] EQ band slot base (band 1)
EQ_BAND_SUB_MAX = 0x26        # ... band 31 (sub = 0x08 + band-1)

# Absolute byte offsets in the 256B IN response (8B header + data offset,
# per src/octapro/protocol/channel.py / packet.py parse_keepalive_knob_vol).
KEEPALIVE_VOLUME_OFFSET = 12   # float32 LE
KEEPALIVE_CHECKSUM_OFFSET = 16
MASTER_BLOCK_VOLUME_OFFSET = 8 + 9  # header(8) + MASTER_VOLUME_OFFSET(9)


def _split_report_id(data: bytes) -> tuple[int, bytes]:
    """Return (prefix_len, normalized_256B_payload) for a raw uhid buffer.

    prefix_len is informational only (logged) -- replies are always sent as
    a flat 256 bytes; wine's extra leading report-ID byte on writes does not
    need to be mirrored back on reads (see commit discussion in shim log
    history: mirroring it broke the connection handshake).
    """
    if len(data) >= 2 and data[0:2] == MAGIC:
        return 0, data[:256].ljust(256, b"\x00")
    if len(data) >= 3 and data[1:3] == MAGIC:
        return 1, data[1:257].ljust(256, b"\x00")
    return 0, data[:256].ljust(256, b"\x00")  # unrecognized framing, best effort


# ---------------------------------------------------------------------------
# ctypes mirror of <linux/uhid.h> (all structs are __attribute__((packed)))
# ---------------------------------------------------------------------------

class uhid_create2_req(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [
        ("name", ctypes.c_uint8 * 128),
        ("phys", ctypes.c_uint8 * 64),
        ("uniq", ctypes.c_uint8 * 64),
        ("rd_size", ctypes.c_uint16),
        ("bus", ctypes.c_uint16),
        ("vendor", ctypes.c_uint32),
        ("product", ctypes.c_uint32),
        ("version", ctypes.c_uint32),
        ("country", ctypes.c_uint32),
        ("rd_data", ctypes.c_uint8 * HID_MAX_DESCRIPTOR_SIZE),
    ]


class uhid_input2_req(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [
        ("size", ctypes.c_uint16),
        ("data", ctypes.c_uint8 * UHID_DATA_MAX),
    ]


class uhid_output_req(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [
        ("data", ctypes.c_uint8 * UHID_DATA_MAX),
        ("size", ctypes.c_uint16),
        ("rtype", ctypes.c_uint8),
    ]


class uhid_get_report_req(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [
        ("id", ctypes.c_uint32),
        ("rnum", ctypes.c_uint8),
        ("rtype", ctypes.c_uint8),
    ]


class uhid_get_report_reply_req(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [
        ("id", ctypes.c_uint32),
        ("err", ctypes.c_uint16),
        ("size", ctypes.c_uint16),
        ("data", ctypes.c_uint8 * UHID_DATA_MAX),
    ]


class uhid_set_report_req(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [
        ("id", ctypes.c_uint32),
        ("rnum", ctypes.c_uint8),
        ("rtype", ctypes.c_uint8),
        ("size", ctypes.c_uint16),
        ("data", ctypes.c_uint8 * UHID_DATA_MAX),
    ]


class uhid_set_report_reply_req(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [
        ("id", ctypes.c_uint32),
        ("err", ctypes.c_uint16),
    ]


class uhid_start_req(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [("dev_flags", ctypes.c_uint64)]


class uhid_event_union(ctypes.Union):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [
        ("create2", uhid_create2_req),
        ("input2", uhid_input2_req),
        ("output", uhid_output_req),
        ("get_report", uhid_get_report_req),
        ("get_report_reply", uhid_get_report_reply_req),
        ("set_report", uhid_set_report_req),
        ("set_report_reply", uhid_set_report_reply_req),
        ("start", uhid_start_req),
    ]


class uhid_event(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [
        ("type", ctypes.c_uint32),
        ("u", uhid_event_union),
    ]


EVENT_SIZE = ctypes.sizeof(uhid_event)


def _set_bytes(field: ctypes.Array, data: bytes) -> None:
    ctypes.memmove(field, data, min(len(data), len(field)))


# ---------------------------------------------------------------------------
# Replay table
# ---------------------------------------------------------------------------

class ReplayTable:
    def __init__(self, path: Path):
        raw = json.loads(path.read_text())
        self.by_sig = {k: bytes.fromhex(v) for k, v in raw["by_signature"].items()}


# ---------------------------------------------------------------------------
# Shim
# ---------------------------------------------------------------------------

class UhidShim:
    def __init__(
        self,
        device_path: str,
        report_descriptor: bytes,
        table: ReplayTable,
        log_path: Path,
        ms_timestamps: bool = False,
        stateless: bool = False,
    ):
        self.ms_timestamps = ms_timestamps
        self.table = table
        # Shared stateful amp model; None with --stateless (old static replay).
        self.state: AmpState | None = (
            None if stateless else AmpState.from_replay_table(table.by_sig)
        )
        # Mutable per-signature response state, seeded from the static replay
        # table. Writes we understand (currently: master volume) patch this
        # in place, so later reads reflect what was actually written instead
        # of replaying a stale captured snapshot.
        self.live: dict[str, bytearray] = {
            sig: bytearray(resp) for sig, resp in table.by_sig.items()
        }
        self.last_response = bytes(256)
        try:
            self.fd = os.open(device_path, os.O_RDWR)
        except OSError as e:
            raise SystemExit(
                f"cannot open {device_path}: {e}. Run with sudo, or add a udev "
                f"rule granting your user access to /dev/uhid."
            ) from e
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_file = log_path.open("a")
        self._create(report_descriptor)

    def _write_event(self, ev: uhid_event) -> None:
        os.write(self.fd, ctypes.string_at(ctypes.addressof(ev), ctypes.sizeof(ev)))

    def _create(self, rd: bytes) -> None:
        ev = uhid_event()
        ev.type = UHID_CREATE2
        c = ev.u.create2
        _set_bytes(c.name, DEVICE_NAME)
        c.rd_size = len(rd)
        c.bus = BUS_USB
        c.vendor = VID
        c.product = PID
        c.version = 0
        c.country = 0
        _set_bytes(c.rd_data, rd)
        self._write_event(ev)
        self._log(f"CREATE2 sent (rd_size={len(rd)}, vid=0x{VID:04x}, pid=0x{PID:04x})")

    def destroy(self) -> None:
        ev = uhid_event()
        ev.type = UHID_DESTROY
        try:
            self._write_event(ev)
        except OSError:
            pass
        os.close(self.fd)
        self._log("DESTROY sent, fd closed")
        self.log_file.close()

    def _log(self, msg: str) -> None:
        now = time.time()
        stamp = time.strftime("%H:%M:%S", time.localtime(now))
        if self.ms_timestamps:
            stamp += f".{int(now * 1000) % 1000:03d}"
        line = f"[{stamp}] {msg}"
        print(line, flush=True)
        self.log_file.write(line + "\n")
        self.log_file.flush()

    def _send_input2(self, payload: bytes) -> None:
        ev = uhid_event()
        ev.type = UHID_INPUT2
        ev.u.input2.size = len(payload)
        _set_bytes(ev.u.input2.data, payload)
        self._write_event(ev)

    def _lookup(self, payload: bytes) -> tuple[bytes, bool]:
        """Return (response, matched) for a de-framed 256B OUT payload."""
        if len(payload) < 8:
            return ACK_SHORT, False
        cmd, addr, sub, _name = classify_out(payload)
        sig = f"{cmd:02x}:{addr:04x}:{sub:04x}"
        if self.state is not None:
            served = self.state.serve(payload)
            if served is not None:
                return served, True
        if sig in self.live:
            return bytes(self.live[sig]), True
        return ACK_SHORT, False

    def _apply_write_effects(self, payload: bytes) -> str | None:
        """Patch self.live if this OUTPUT is a write we understand. Returns
        a human-readable description of what was applied, or None."""
        if (
            len(payload) >= 11
            and payload[2] == 0x08
            and payload[4:6] == MASTER_VOLUME_ADDR
            and payload[6] == MASTER_VOLUME_SUB_BYTE
        ):
            db = struct.unpack_from("<f", payload, 7)[0]
            self._set_master_volume(db)
            return f"MASTER VOLUME WRITE -> {db:+.2f} dB (live state updated)"
        if (
            len(payload) >= 11
            and payload[2] == 0x08
            and payload[4] == 0xB7
            and 1 <= payload[5] <= 10
            and payload[6] == CHANNEL_GAIN_SUB_BYTE
        ):
            ch = payload[5]
            db = struct.unpack_from("<f", payload, 7)[0]
            return f"CH{ch} FADER -> {db:+.2f} dB (CMD 0x08 sub 0x03)"
        if (
            len(payload) >= 11
            and payload[2] == 0x08
            and payload[4] == 0xB7
            and 1 <= payload[5] <= 10
            and payload[6] == CHANNEL_DELAY_SUB_BYTE
        ):
            ch = payload[5]
            ms = struct.unpack_from("<f", payload, 7)[0]
            return f"CH{ch} DELAY -> {ms:.3f} ms (CMD 0x08 sub 0x04)"
        if (
            len(payload) >= 8
            and payload[2] == 0x05
            and payload[4:6] == MASTER_VOLUME_ADDR
            and payload[6] == MUTE_SUB_BYTE_MASTER
        ):
            state = "MUTE" if payload[7] else "UNMUTE"
            return f"MASTER {state} (CMD 0x05 sub 0x0d)"
        if (
            len(payload) >= 8
            and payload[2] == 0x05
            and payload[4] == 0xB7
            and 1 <= payload[5] <= 10
            and payload[6] == MUTE_SUB_BYTE_CHANNEL
            and payload[7] in (0x00, 0x01)
        ):
            ch = payload[5]
            state = "MUTE" if payload[7] else "UNMUTE"
            return f"CH{ch} {state} (CMD 0x05 sub 0x0{payload[7]}01)"
        if (
            len(payload) >= 8
            and payload[2] == 0x05
            and payload[4] == 0xB7
            and 1 <= payload[5] <= 10
            and payload[6] == PHASE_SUB_BYTE
            and payload[7] in (0x00, 0x01)
        ):
            ch = payload[5]
            state = "180 (inverted)" if payload[7] else "0 (normal)"
            return f"CH{ch} PHASE {state} (CMD 0x05 sub 0x02)"
        if (
            len(payload) >= 8
            and payload[2] == 0x05
            and payload[4] == 0xB7
            and 1 <= payload[5] <= 10
            and payload[6] == EQ_PASS_SUB_BYTE
            and payload[7] in (0x00, 0x01)
        ):
            ch = payload[5]
            state = "BYPASS" if payload[7] else "ENGAGED"
            return f"CH{ch} EQ PASS {state} (CMD 0x05 sub 0x07)"
        if (
            len(payload) >= 8
            and payload[2] == 0x05
            and payload[4:6] == MASTER_VOLUME_ADDR
            and payload[6] == EQ_PASS_SUB_BYTE
            and (1 <= payload[7] <= 10 or payload[7] == 0xFF)
        ):
            who = "ALL channels" if payload[7] == 0xFF else f"CH{payload[7]}"
            return f"{who} EQ RESET (CMD 0x05 sub 0x07 @ master addr)"
        if (
            len(payload) >= 11
            and payload[2] == 0x08
            and payload[4:6] == MASTER_VOLUME_ADDR
            and payload[6] == 0x12
        ):
            db = struct.unpack_from("<f", payload, 7)[0]
            return f"NOISE GATE SET -> {db:+.1f} dB (CMD 0x08 sub 0x12)"
        if (
            len(payload) >= 8
            and payload[2] == 0x05
            and payload[4:6] == MASTER_VOLUME_ADDR
            and payload[6] == 0x29
            and payload[7] in (0x00, 0x01)
        ):
            return f"NOISE GATE {'ON' if payload[7] else 'OFF'} (CMD 0x05 sub 0x29)"
        if (
            len(payload) >= 8
            and payload[2] == 0x04
            and payload[4] == 0xB0
            and payload[6] == 0x12
            and payload[7] == 0xA2
        ):
            return "NOISE GATE GET (CMD 0x04 reg 0xa212)"
        if (
            len(payload) >= 8
            and payload[2] == 0x08
            and payload[4:6] == MASTER_VOLUME_ADDR
            and payload[6] == 0x06
            and 1 <= (payload[7] & 0x7F) <= 6
        ):
            slot = payload[7] & 0x7F
            act = "SAVE" if payload[7] & 0x80 else "RECALL"
            return f"PRESET {act} M{slot} (CMD 0x08 sub 0x06)"
        if (
            len(payload) >= 8
            and payload[2] == 0x05
            and payload[4:6] == MASTER_VOLUME_ADDR
            and payload[6] == SOURCE_LOW_SUB_BYTE
            and 0 <= payload[7] <= 3
        ):
            names = {0: "high level", 1: "low level", 2: "opt", 3: "USB audio"}
            return f"LOW SOURCE {names[payload[7]]} (CMD 0x05 sub 0x26)"
        if (
            len(payload) >= 8
            and payload[2] == 0x05
            and payload[4:6] == MASTER_VOLUME_ADDR
            and payload[6] == SOURCE_HIGH_SUB_BYTE
            and 0 <= payload[7] <= 1
        ):
            names = {0: "BT", 1: "USB disk"}
            return f"HIGH SOURCE {names[payload[7]]} (CMD 0x05 sub 0x0e)"
        if (
            len(payload) >= 8
            and payload[2] == 0x05
            and payload[4] == 0xB7
            and 1 <= payload[5] <= 10
            and payload[6] == SPEAKER_TYPE_SUB_BYTE
            and 1 <= payload[7] <= 6
        ):
            ch = payload[5]
            names = {1: "HF", 2: "MF", 3: "LF", 4: "MHF", 5: "MLF", 6: "FF"}
            return f"CH{ch} SPEAKER TYPE {names[payload[7]]} (CMD 0x05 sub 0x30)"
        if (
            len(payload) >= 36
            and payload[2] == 0x20
            and payload[4] == 0xB7
            and 1 <= payload[5] <= 10
        ):
            ch = payload[5]
            # HL = high-level bank [7:13], LL = low-level (RCA) bank [15:21]
            # (re-decoded 2026-12-09, see constants.ROUTING_CROSSPOINTS)
            xp = {**{f"HL-{i}": 6 + i for i in range(1, 7)},
                  **{f"LL-{i}": 14 + i for i in range(1, 7)},
                  "BT-L": 23, "BT-R": 24, "UDISK-L": 25, "UDISK-R": 26,
                  "OPT-L": 27, "OPT-R": 28, "USB-L": 31, "USB-R": 32}
            cps = [f"{n}={payload[o] - 0x80}%" for n, o in xp.items() if payload[o] > 0x80]
            return f"CH{ch} ROUTING ROW: {', '.join(cps)} (CMD 0x20)"
        if (
            len(payload) >= 32
            and payload[2] == 0x1C
            and payload[4:6] == MASTER_VOLUME_ADDR
            and payload[6] == BRIDGE_SUB_BYTE
        ):
            bridged = bool(payload[19] & 0x80)
            return f"BRIDGE CH7+CH8 {'ON' if bridged else 'OFF'} (CMD 0x1c sub 0x28)"
        if (
            len(payload) >= 48
            and payload[2] == 0x2C
            and payload[4:6] == MASTER_VOLUME_ADDR
            and payload[6] == 0xC0
        ):
            gains = struct.unpack_from("<10f", payload, 7)
            return "ALL GAINS (CMD 0x2c): " + ", ".join(f"{g:.1f}" for g in gains)
        if (
            len(payload) >= 13
            and payload[2] == 0x0A
            and payload[4] == 0xB7
            and 1 <= payload[5] <= 10
            and payload[6] in (0x05, 0x06)
        ):
            ch = payload[5]
            kind = "HPF" if payload[6] == 0x05 else "LPF"
            freq = struct.unpack_from("<f", payload, 7)[0]
            slope = (payload[11] + 1) * 6
            ftype = {0: "LR", 1: "Bessel", 2: "Butterworth"}.get(
                payload[12], f"0x{payload[12]:02x}"
            )
            return (
                f"CH{ch} {kind} {freq:g} Hz, {slope} dB/oct, {ftype} "
                f"(CMD 0x0a sub 0x{payload[6]:02x})"
            )
        if (
            len(payload) >= 13
            and payload[2] == 0x0A
            and payload[4] == 0xB7
            and 1 <= payload[5] <= 10
            and EQ_BAND_SUB_MIN <= payload[6] <= EQ_BAND_SUB_MAX
        ):
            ch = payload[5]
            band = payload[6] - EQ_BAND_SUB_MIN + 1  # sub = 0x08 + (band-1)
            freq = struct.unpack_from("<f", payload, 7)[0]
            db = (payload[11] - 0x78) / 10.0
            q = payload[12] / 10.0
            return (
                f"CH{ch} EQ band {band} ({freq:g} Hz) gain {db:+.1f} dB "
                f"Q {q:.1f} (CMD 0x0a sub 0x{payload[6]:02x})"
            )
        return None

    def _apply_state(self, payload: bytes) -> None:
        """Feed the write to the amp model; log only the dangerous cases."""
        if self.state is None:
            return
        for effect in self.state.apply(payload):
            if "forced" in effect or "factory reset" in effect:
                self._log(f"STATE: {effect}")

    def _set_master_volume(self, db: float) -> None:
        fbytes = struct.pack("<f", db)
        ka = self.live.get(KEEPALIVE_SIG)
        if ka is not None:
            ka[KEEPALIVE_VOLUME_OFFSET : KEEPALIVE_VOLUME_OFFSET + 4] = fbytes
            ka[KEEPALIVE_CHECKSUM_OFFSET] = (sum(ka[8:16]) - 0x70) & 0xFF
        mr = self.live.get(MASTER_READ_SIG)
        if mr is not None:
            mr[MASTER_BLOCK_VOLUME_OFFSET : MASTER_BLOCK_VOLUME_OFFSET + 4] = fbytes

    def _log_request(
        self, kind: str, payload: bytes, matched: bool, extra: str = "", note: str | None = None
    ) -> None:
        cmd, addr, sub, name = classify_out(payload) if len(payload) >= 8 else (0, 0, 0, "?")
        tag = note or (
            "known" if matched else "**UNMATCHED -- candidate for a not-yet-decoded command**"
        )
        self._log(
            f"{kind}{extra} cmd=0x{cmd:02x} addr=0x{addr:04x} sub=0x{sub:04x} [{name}] {tag}\n"
            f"    req: {payload.hex(' ')}"
        )

    def _handle_output(self, ev: uhid_event) -> None:
        size = ev.u.output.size
        raw = bytes(ev.u.output.data[:size])
        _prefix_len, payload = _split_report_id(raw)
        note = self._apply_write_effects(payload)
        self._apply_state(payload)
        response, matched = self._lookup(payload)
        self._log_request(
            "OUTPUT",
            payload,
            matched or bool(note),
            extra=f" rtype={ev.u.output.rtype} size={size}",
            note=note,
        )
        self.last_response = response
        self._send_input2(response)

    def _handle_get_report(self, ev: uhid_event) -> None:
        req_id = ev.u.get_report.id
        self._log(
            f"GET_REPORT id={req_id} rnum={ev.u.get_report.rnum} "
            f"rtype={ev.u.get_report.rtype} -> replaying last response"
        )
        reply = uhid_event()
        reply.type = UHID_GET_REPORT_REPLY
        reply.u.get_report_reply.id = req_id
        reply.u.get_report_reply.err = 0
        reply.u.get_report_reply.size = len(self.last_response)
        _set_bytes(reply.u.get_report_reply.data, self.last_response)
        self._write_event(reply)

    def _handle_set_report(self, ev: uhid_event) -> None:
        req_id = ev.u.set_report.id
        size = ev.u.set_report.size
        raw = bytes(ev.u.set_report.data[:size])
        _prefix_len, payload = _split_report_id(raw)
        note = self._apply_write_effects(payload)
        self._apply_state(payload)
        response, matched = self._lookup(payload)
        self._log_request(
            "SET_REPORT",
            payload,
            matched or bool(note),
            extra=f" id={req_id} rtype={ev.u.set_report.rtype} size={size}",
            note=note,
        )
        self.last_response = response
        reply = uhid_event()
        reply.type = UHID_SET_REPORT_REPLY
        reply.u.set_report_reply.id = req_id
        reply.u.set_report_reply.err = 0
        self._write_event(reply)

    def run(self) -> None:
        self._log(f"listening on fd={self.fd} ...")
        try:
            while True:
                raw = os.read(self.fd, EVENT_SIZE)
                if not raw:
                    break
                ev = uhid_event.from_buffer_copy(raw.ljust(EVENT_SIZE, b"\x00"))
                if ev.type == UHID_START:
                    self._log(f"START dev_flags=0x{ev.u.start.dev_flags:x}")
                elif ev.type == UHID_OPEN:
                    self._log("OPEN (hidraw node opened)")
                elif ev.type == UHID_CLOSE:
                    self._log("CLOSE (hidraw node closed)")
                elif ev.type == UHID_STOP:
                    self._log("STOP")
                elif ev.type == UHID_OUTPUT:
                    self._handle_output(ev)
                elif ev.type == UHID_GET_REPORT:
                    self._handle_get_report(ev)
                elif ev.type == UHID_SET_REPORT:
                    self._handle_set_report(ev)
                else:
                    self._log(f"unhandled event type={ev.type}")
        except KeyboardInterrupt:
            self._log("interrupted, shutting down")


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--device", default=UHID_DEV)
    p.add_argument("--report-descriptor", default=str(REPORT_DESCRIPTOR_PATH))
    p.add_argument("--replay-table", default=str(REPLAY_TABLE_PATH))
    p.add_argument("--log", default=str(LOG_PATH))
    p.add_argument(
        "--ms-timestamps",
        action="store_true",
        help="log times as HH:MM:SS.mmm (default HH:MM:SS)",
    )
    p.add_argument(
        "--stateless",
        action="store_true",
        help="old behaviour: static replay (only the master volume is patched), no amp model",
    )
    args = p.parse_args()

    rd = Path(args.report_descriptor).read_bytes()
    table = ReplayTable(Path(args.replay_table))
    shim = UhidShim(args.device, rd, table, Path(args.log), args.ms_timestamps, args.stateless)
    try:
        shim.run()
    finally:
        shim.destroy()


if __name__ == "__main__":
    main()
