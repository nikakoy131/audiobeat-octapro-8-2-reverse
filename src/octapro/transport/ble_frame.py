"""Pure BLE response-frame helpers for the OctaPro AE00 GATT bridge.

The BLE link carries the identical `e0 a2 …` protocol as USB HID (see
docs/findings/BLE.md), but the response frame is exactly the USB `InPacket`
layout minus its leading 2-byte status word:

    USB (InPacket):   status[0:2] magic[2:4] data_len[4:6] addr[6:8] block[8:]
    BLE (AE02 frame):             magic[0:2] data_len[2:4] addr[4:6] block[6:]

So a reassembled BLE frame is byte-identical to `USB response bytes[2:]` —
prepending a synthetic 2-byte status word turns it back into something
`InPacket` and every downstream parser (`parse_channel_block`,
`parse_master_block`, ...) decode unchanged. No command-layer parsing changes
are needed for BLE.

These are plain functions (no `bleak` import) so they're unit-testable
offline without the `ble` extra installed.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

MAGIC = b"\xe0\xa2"

# ACK/status frames the vendor app discards, not response payload
# (docs/findings/BLE.md "Response framing").
ACK_PREFIXES: tuple[bytes, ...] = (b"\xee\xbb", b"\xee\x55", b"\xbe\x70\x1d\x00", b"\xbe\x70\x22")

# Synthetic status word prepended to a reassembled BLE frame to match the USB
# InPacket layout. No parser inspects this value for correctness (only
# `InPacket.status_known` warns on an unrecognized one), so a fixed
# placeholder is used rather than trying to guess the USB-side status code.
SYNTHETIC_STATUS = b"\x00\x00"

# What `transact()` returns for a write over BLE: the USB-layout generic ACK (status 0x0002,
# `ee bb`), zero padded to the USB report size, so callers keep their contract.
SYNTHETIC_ACK = b"\x02\x00\xee\xbb".ljust(256, b"\x00")


def is_ack_frame(frame: bytes) -> bool:
    """True if `frame` is a short ACK/status notification, not response data."""
    return any(frame.startswith(p) for p in ACK_PREFIXES)


def expected_len(buf: bytes) -> int | None:
    """Total BLE response length = u16_LE(buf[2:4]) + 4, once the header is known.

    Returns None if `buf` isn't long enough yet to read the header.
    """
    if len(buf) < 4 or buf[:2] != MAGIC:
        return None
    return int.from_bytes(buf[2:4], "little") + 4


def reassemble(frames: Iterable[bytes]) -> bytes | None:
    """Concatenate AE02 notification frames into one complete e0a2 response.

    Filters ACK/status frames. Returns None if the frames never accumulate to
    the length the header declares (caller should treat that as a timeout).
    """
    buf = bytearray()
    for frame in frames:
        if is_ack_frame(frame):
            continue
        buf.extend(frame)
        n = expected_len(bytes(buf))
        if n is not None and len(buf) >= n:
            return bytes(buf[:n])
    return None


def normalize_response(ble_frame: bytes) -> bytes:
    """Re-pack a reassembled BLE frame into the USB `InPacket` byte layout."""
    return SYNTHETIC_STATUS + ble_frame


# ---------------------------------------------------------------------------
# Request-aware reassembly and validation (feature 007, FR-006)
# ---------------------------------------------------------------------------

# Largest frame the amp ever sends is the 246-byte channel block; anything declaring more is
# junk that happened to contain the magic bytes.
MAX_FRAME_LEN = 300
HEADER_LEN = 6  # magic[0:2] dlen[2:4] addr[4:6]
CHANNEL_DLEN = 242
MASTER_DLEN = 0x89
CHANNEL_FRAME_LEN = CHANNEL_DLEN + 4
_CHANNEL_TRAILER_OFFSET = HEADER_LEN + 239
_CHANNEL_TRAILER_CONST = 0x12


@dataclass(frozen=True)
class ExpectedReply:
    """What reply, if any, a request is answered with over BLE."""

    kind: str  # "read": an `e0 a2` data frame follows; "write": only ACK frames
    dlen: int | None  # declared length field of the reply (None = any)
    addr: int | None  # u16 LE of frame[4:6] (None = any)


def expected_reply(pkt: bytes) -> ExpectedReply:
    """Classify an OUT packet: READ_BLOCK and the CMD 0x04 queries at `0x00b0` are reads.

    Every other builder (session open included) is a write; per the owner's field-tested
    Android app a write is acknowledged by short ACK frames only (unverified on hardware for the
    commands that app never sends), so it completes on the GATT write acknowledgement.
    """
    if len(pkt) >= 8 and pkt[0:2] == MAGIC and pkt[4] == 0xB0 and pkt[5] == 0x00:
        if pkt[2] == 0x05 and pkt[6] == 0x04 and pkt[7] <= 10:
            ch = pkt[7]
            return ExpectedReply("read", MASTER_DLEN if ch == 0 else CHANNEL_DLEN, (ch << 8) | 0xB0)
        if pkt[2] == 0x04:
            return ExpectedReply("read", None, 0x00B0)
    return ExpectedReply("write", None, None)


def channel_trailer_ok(frame: bytes) -> bool:
    """Integrity check for a 240-byte channel block in BLE frame layout.

    `block[239] == (sum(frame[2:245]) - 0x12) & 0xFF` (dlen + addr + block[0:239]); holds for all
    fixture and replay-table channel blocks. Frames that are not channel blocks pass vacuously.
    """
    if (
        len(frame) < 6
        or int.from_bytes(frame[2:4], "little") != CHANNEL_DLEN
        or frame[4] != 0xB0
        or not 1 <= frame[5] <= 10
    ):
        return True
    if len(frame) < CHANNEL_FRAME_LEN:
        return False
    want = (sum(frame[2:_CHANNEL_TRAILER_OFFSET]) - _CHANNEL_TRAILER_CONST) & 0xFF
    return frame[_CHANNEL_TRAILER_OFFSET] == want


def usb_response_to_frame(resp: bytes) -> bytes:
    """The BLE frame equivalent of a USB InPacket response (status word dropped, length cut)."""
    dlen = int.from_bytes(resp[4:6], "little")
    return bytes(resp[2 : 2 + dlen + 4])


class Reassembler:
    """Sans-io AE02 notification reassembler for one outstanding request at a time.

    `start()` arms it with the request's `ExpectedReply`; `feed()` takes one notification and
    returns the complete matching frame (or None). ACK frames are ignored, junk before the magic
    resyncs, and a complete frame that does not match the request (other channel, other length,
    the echo of a write) is skipped whole and counted in `stale_frames`.
    """

    def __init__(self, on_event: Callable[[str], None] | None = None) -> None:
        self._buf = bytearray()
        self._skip = 0
        self._expected: ExpectedReply | None = None
        self._deadline: float | None = None
        self._on_event = on_event
        self.stale_frames = 0
        self.ack_frames = 0
        self.resyncs = 0

    @property
    def partial_bytes(self) -> int:
        return len(self._buf)

    def _event(self, text: str) -> None:
        if self._on_event is not None:
            self._on_event(text)

    def start(self, expected: ExpectedReply, now: float, timeout_s: float) -> None:
        self._buf.clear()
        self._skip = 0
        self._expected = expected
        self._deadline = now + timeout_s

    def reset(self) -> None:
        self._buf.clear()
        self._skip = 0
        self._expected = None
        self._deadline = None

    def expired(self, now: float) -> bool:
        return self._deadline is not None and now >= self._deadline

    def _matches(self, dlen: int, addr: int) -> bool:
        e = self._expected
        if e is None or e.kind != "read":
            return False
        return (e.dlen is None or e.dlen == dlen) and (e.addr is None or e.addr == addr)

    def feed(self, chunk: bytes, now: float) -> bytes | None:  # noqa: ARG002 - keeps the API clock-ready
        if is_ack_frame(chunk):
            self.ack_frames += 1
            self._event(f"ack {chunk[:4].hex()}")
            return None
        buf = self._buf
        buf.extend(chunk)
        while True:
            if self._skip:
                n = min(self._skip, len(buf))
                del buf[:n]
                self._skip -= n
                if self._skip:
                    return None
            i = buf.find(MAGIC)
            if i < 0:
                if buf:
                    keep = 1 if buf[-1:] == MAGIC[:1] else 0
                    del buf[: len(buf) - keep]
                    self.resyncs += 1
                    self._event("junk dropped")
                return None
            if i > 0:
                del buf[:i]
                self.resyncs += 1
                self._event(f"resync, {i} junk bytes dropped")
            if len(buf) < HEADER_LEN:
                return None
            dlen = int.from_bytes(buf[2:4], "little")
            total = dlen + 4
            if total > MAX_FRAME_LEN or total < HEADER_LEN:
                del buf[:2]
                self.resyncs += 1
                self._event("bad header, resync")
                continue
            if not self._matches(dlen, int.from_bytes(buf[4:6], "little")):
                self.stale_frames += 1
                self._event(f"stale frame dlen={dlen} addr={buf[4]:02x}{buf[5]:02x}")
                self._skip = total
                continue
            if len(buf) < total:
                return None
            frame = bytes(buf[:total])
            del buf[:total]
            self._expected = None
            self._deadline = None
            return frame
