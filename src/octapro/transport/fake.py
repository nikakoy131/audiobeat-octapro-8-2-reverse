"""In-memory fake amplifier (`fake` transport; engine, tests and UI development only).

Serves the session-open ack, the keepalive echo and READ_BLOCK responses for CH0..CH10 from
a fixture generated from `docs/replay_table.json` (`scripts/gen_fake_device.py`), and patches
its stored blocks when it sees EQ band / gain / delay / mute / phase / HPF / LPF / master
volume writes, so reads reflect writes. Every received packet is recorded in `.sent`; packets
it does not understand get the generic `ee bb` ack. It is selectable only through an explicit
override and is never saved in the config.
"""

import importlib.resources
import json

from octapro.protocol.channel import (
    EQ_BLOCK_OFFSET,
    MASTER_VOLUME_OFFSET,
    MUTE_FLAG_OFFSET,
    PHASE_INVERT_OFFSET,
)
from octapro.protocol.constants import EQ_BAND_STRIDE
from octapro.protocol.packet import build_session_open
from octapro.transport.base import KeepaliveMixin

_HDR = 8  # block data starts at byte 8 of a 256-byte IN packet
_KEEPALIVE_VOL = 12  # float32 at [12:16], checksum at [16]
_KEEPALIVE_CSUM = 16


def _load_fixture() -> dict:
    res = importlib.resources.files("octapro.transport").joinpath("fake_device.json")
    data: dict = json.loads(res.read_text())
    return data


class FakeTransport(KeepaliveMixin):
    def __init__(self, device_index: int = 0) -> None:
        super().__init__()
        fx = _load_fixture()
        self._ack = bytes.fromhex(fx["session_open_ack"])
        self._keepalive = bytearray.fromhex(fx["keepalive"])
        self._write_param = {k: bytes.fromhex(v) for k, v in fx["write_param"].items()}
        self._blocks = {int(k): bytearray.fromhex(v) for k, v in fx["read_blocks"].items()}
        self._device_index = device_index
        self.device_count: int | None = None
        self.sent: list[bytes] = []
        self._open = False

    def open(self) -> None:
        self.device_count = 1
        self._open = True
        self.transact(bytes(build_session_open()))

    def close(self) -> None:
        self._stop_keepalive()
        self._open = False

    def __enter__(self) -> "FakeTransport":
        self.open()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # ------------------------------------------------------------------

    def transact(self, payload: bytes) -> bytes:
        assert len(payload) == 256, f"payload must be 256 bytes, got {len(payload)}"
        with self._lock:
            pkt = bytes(payload)
            self.sent.append(pkt)
            return self._respond(pkt)

    def _respond(self, pkt: bytes) -> bytes:
        cmd, addr, sub = pkt[2], pkt[4] | (pkt[5] << 8), pkt[6] | (pkt[7] << 8)
        if cmd == 0x04 and addr == 0x00B0:
            if sub == 0xA515:
                return bytes(self._keepalive)
            known = self._write_param.get(f"{sub:04x}")
            return known if known is not None else self._ack
        if cmd == 0x05 and addr == 0x00B0 and (sub & 0xFF) == 0x04 and (sub >> 8) <= 10:
            return bytes(self._blocks[sub >> 8])
        self._apply_write(pkt)
        return self._ack

    # ------------------------------------------------------------------

    def _apply_write(self, pkt: bytes) -> None:
        cmd, ch, sub_byte, b7 = pkt[2], pkt[5], pkt[6], pkt[7]
        if pkt[4] != 0xB7 or ch not in self._blocks:
            return
        blk = self._blocks[ch]
        if cmd == 0x0A and ch >= 1:
            if 0x08 <= sub_byte <= 0x26:
                off = _HDR + EQ_BLOCK_OFFSET + (sub_byte - 0x08) * EQ_BAND_STRIDE
                blk[off : off + 4] = pkt[7:11]
                blk[off + 4] = pkt[11]
                blk[off + 5] = pkt[12]
            elif sub_byte in (0x05, 0x06):
                base = _HDR + (39 if sub_byte == 0x05 else 45)
                blk[base : base + 4] = pkt[7:11]
                blk[base + 4] = pkt[11]
                blk[base + 5] = pkt[12]
        elif cmd == 0x08:
            value = pkt[7:11]
            if ch == 0 and sub_byte == 0x0C:
                blk[_HDR + MASTER_VOLUME_OFFSET : _HDR + MASTER_VOLUME_OFFSET + 4] = value
                self._keepalive[_KEEPALIVE_VOL : _KEEPALIVE_VOL + 4] = value
                self._keepalive[_KEEPALIVE_CSUM] = (
                    sum(self._keepalive[8:_KEEPALIVE_VOL + 4]) - 0x70
                ) & 0xFF
            elif ch >= 1 and sub_byte == 0x03:
                blk[_HDR + 31 : _HDR + 35] = value
            elif ch >= 1 and sub_byte == 0x04:
                blk[_HDR + 35 : _HDR + 39] = value
        elif cmd == 0x05 and ch >= 1 and b7 in (0, 1):
            if sub_byte == 0x01:
                blk[_HDR + MUTE_FLAG_OFFSET] = b7
            elif sub_byte == 0x02:
                blk[_HDR + PHASE_INVERT_OFFSET] = b7
