"""Offline tests for octapro.transport.ble_frame — no bleak, no hardware.

Builds a synthetic channel-block response in both the USB InPacket layout and
the BLE AE02 layout (see ble_frame.py module docstring for the byte-offset
relationship) and proves reassemble()+normalize_response() turns fragmented
BLE notifications back into something InPacket/parse_channel_block decode
identically to the USB response.
"""

import struct

from octapro.protocol.channel import BLOCK_LEN, parse_channel_block
from octapro.protocol.constants import STATUS_CHANNEL
from octapro.protocol.packet import InPacket
from octapro.transport.ble_frame import (
    ACK_PREFIXES,
    expected_len,
    is_ack_frame,
    normalize_response,
    reassemble,
)


def _channel_block(gain_db: float = -6.0, speaker_type: int = 0x06) -> bytes:
    data = bytearray(BLOCK_LEN)
    struct.pack_into("<f", data, 31, gain_db)
    struct.pack_into("<f", data, 39, 80.0)  # HPF
    struct.pack_into("<f", data, 45, 3500.0)  # LPF
    data[52] = speaker_type
    for i in range(31):
        off = 53 + i * 6
        struct.pack_into("<f", data, off, 1000.0)
        data[off + 4] = 0x78  # 0 dB
        data[off + 5] = 0x0A  # default Q
    return bytes(data)


def _usb_response(ch: int, data: bytes) -> bytes:
    """A synthetic USB InPacket-layout response: status+magic+len+addr+data."""
    addr = 0x00B7 + ch * 0x0100
    return (
        struct.pack("<H", STATUS_CHANNEL)
        + b"\xe0\xa2"
        + struct.pack("<H", len(data))
        + struct.pack("<H", addr)
        + data
    )


def _ble_response(ch: int, data: bytes) -> bytes:
    """A synthetic BLE AE02-layout response for the same read.

    Per docs/findings/BLE.md "Response framing": total wire length =
    u16_LE(datalen_field) + 4, and a live CH1 read had datalen_field=242
    (same wire value USB reports) but only 246 total bytes arrived — i.e.
    the transmitted block is 2 bytes shorter than USB's (240 vs 242). Those
    2 bytes are channel.py's documented [240:242] padding zeros, so this
    doesn't lose any decoded field; `parse_channel_block` decodes it
    identically either way (confirmed live, per BLE.md).
    """
    addr = 0x00B7 + ch * 0x0100
    assert data[-2:] == b"\x00\x00", "test fixture must end in the documented padding zeros"
    return b"\xe0\xa2" + struct.pack("<H", len(data)) + struct.pack("<H", addr) + data[:-2]


def _chunks(buf: bytes, size: int) -> list[bytes]:
    return [buf[i : i + size] for i in range(0, len(buf), size)]


class TestIsAckFrame:
    def test_known_ack_prefixes_detected(self):
        for prefix in ACK_PREFIXES:
            assert is_ack_frame(prefix + b"\x00\x00")

    def test_data_frame_not_ack(self):
        assert not is_ack_frame(b"\xe0\xa2\x01\x00\xb7\x01\x00")


class TestExpectedLen:
    def test_short_buffer_returns_none(self):
        assert expected_len(b"\xe0\xa2\x01") is None

    def test_wrong_magic_returns_none(self):
        assert expected_len(b"\xff\xff\x01\x00") is None

    def test_computed_from_header(self):
        # data_len=242 at [2:4] -> total = 242 + 4
        buf = b"\xe0\xa2" + struct.pack("<H", 242)
        assert expected_len(buf) == 246


class TestReassembleAndNormalize:
    def test_full_channel_block_roundtrips_and_matches_usb_decode(self):
        ch = 1
        data = _channel_block(gain_db=-7.0, speaker_type=0x06)
        usb_resp = _usb_response(ch, data)
        ble_frame_expected = _ble_response(ch, data)

        # Fragment as AE02 notifications would arrive (small MTU chunks),
        # with an ACK frame interleaved before the data starts.
        notifications = [ACK_PREFIXES[1] + b"\x00" * 6, *_chunks(ble_frame_expected, 20)]
        reassembled = reassemble(notifications)
        assert reassembled == ble_frame_expected

        normalized = normalize_response(reassembled)
        ip = InPacket(normalized)
        assert ip.magic == b"\xe0\xa2"
        assert ip.addr == 0x00B7 + ch * 0x0100
        assert ip.data == data[:-2]  # BLE drops the trailing [240:242] padding zeros

        # The decoded channel block is identical whichever path it came from —
        # the 2 dropped bytes are pure padding (channel.py [240:242]).
        via_ble = parse_channel_block(ip.data, ch=ch)
        via_usb = parse_channel_block(InPacket(usb_resp).data, ch=ch)
        assert via_ble.gain_db == via_usb.gain_db == -7.0
        assert via_ble.hpf_freq_hz == via_usb.hpf_freq_hz
        assert via_ble.speaker_type_byte == via_usb.speaker_type_byte == 0x06
        assert via_ble.eq_bands == via_usb.eq_bands

    def test_ack_only_stream_does_not_reassemble(self):
        assert reassemble([ACK_PREFIXES[0] + b"\x00" * 6]) is None

    def test_incomplete_stream_returns_none(self):
        ble_frame = _ble_response(1, _channel_block())
        # withhold the last chunk
        chunks = _chunks(ble_frame, 20)[:-1]
        assert reassemble(chunks) is None

    def test_extra_trailing_bytes_are_truncated_to_expected_len(self):
        ble_frame = _ble_response(1, _channel_block())
        reassembled = reassemble([ble_frame + b"\x00\x00\x00"])
        assert reassembled == ble_frame


# ---------------------------------------------------------------------------
# Feature 007 (T001): request-aware reassembler, expected_reply, trailer check
# ---------------------------------------------------------------------------

import json  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402

from octapro.protocol import packet as pk  # noqa: E402
from octapro.transport.amp_state import load_fixture  # noqa: E402
from octapro.transport.ble_frame import (  # noqa: E402
    ExpectedReply,
    Reassembler,
    channel_trailer_ok,
    expected_reply,
    usb_response_to_frame,
)

_FX = load_fixture()


def _fx_frame(ch: int) -> bytes:
    return usb_response_to_frame(bytes.fromhex(_FX["read_blocks"][str(ch)]))


def _fw_frame() -> bytes:
    return usb_response_to_frame(bytes.fromhex(_FX["write_param"]["80f0"]))


def _feed_all(r: Reassembler, chunks: list[bytes], now: float = 0.0) -> bytes | None:
    out = None
    for c in chunks:
        got = r.feed(c, now)
        if got is not None:
            out = got
    return out


class TestExpectedReply:
    def test_read_block_channels(self):
        for ch in range(11):
            e = expected_reply(bytes(pk.build_read_channel(ch)))
            assert e.kind == "read"
            assert e.addr == (ch << 8) | 0xB0
            assert e.dlen == (0x89 if ch == 0 else 242)

    def test_cmd04_queries_at_00b0_are_reads(self):
        for pkt in (pk.build_keepalive(), pk.build_noise_gate_get(),
                    pk.build_write_param(0x00B0, 0x9909, csum=0x94),
                    pk.build_write_param(0x00B0, 0x80F0, csum=0x94)):
            e = expected_reply(bytes(pkt))
            assert e == ExpectedReply("read", None, 0x00B0)

    def test_everything_else_is_a_write(self):
        for pkt in (
            pk.build_session_open(), pk.build_write_master_volume(-10.0),
            pk.build_channel_gain(1, -3.0), pk.build_mute(1, True), pk.build_bridge(True),
            pk.build_eq_band(1, 3, 1.0, 1000.0, 1.0), pk.build_preset_save(1),
        ):
            assert expected_reply(bytes(pkt)).kind == "write"


class TestChannelTrailer:
    def test_all_fixture_channel_blocks(self):
        for ch in range(1, 11):
            assert channel_trailer_ok(_fx_frame(ch)), ch

    def test_every_replay_table_channel_block(self):
        path = Path(__file__).resolve().parents[1] / "docs" / "replay_table.json"
        table = json.loads(path.read_text())
        n = 0
        for section in table.values():
            for hexresp in section.values():
                if not isinstance(hexresp, str):
                    continue
                frame = usb_response_to_frame(bytes.fromhex(hexresp))
                if int.from_bytes(frame[2:4], "little") == 242 and 1 <= frame[5] <= 10:
                    assert channel_trailer_ok(frame)
                    n += 1
        assert n >= 10

    def test_corruption_is_detected(self):
        f = bytearray(_fx_frame(3))
        f[40] ^= 0x01
        assert not channel_trailer_ok(bytes(f))

    def test_non_channel_frames_pass_vacuously(self):
        assert channel_trailer_ok(_fx_frame(0))
        assert channel_trailer_ok(_fw_frame())


class TestReassembler:
    @pytest.mark.parametrize("mtu", [23, 185, 247])
    @pytest.mark.parametrize("which", ["ch", "master", "fw"])
    def test_chunking(self, mtu: int, which: str):
        frame, req = {
            "ch": (_fx_frame(4), pk.build_read_channel(4)),
            "master": (_fx_frame(0), pk.build_read_channel(0)),
            "fw": (_fw_frame(), pk.build_write_param(0x00B0, 0x80F0, csum=0x94)),
        }[which]
        r = Reassembler()
        r.start(expected_reply(bytes(req)), 0.0, 8.0)
        assert _feed_all(r, _chunks(frame, mtu - 3)) == frame
        assert r.stale_frames == 0

    def test_acks_anywhere_are_ignored(self):
        frame = _fx_frame(2)
        chunks = _chunks(frame, 20)
        mixed = [b"\xee\xbb", chunks[0], b"\xee\xbb\x00", *chunks[1:5], b"\xbe\x70\x1d\x00\x01",
                 *chunks[5:], b"\xee\xbb"]
        r = Reassembler()
        r.start(expected_reply(bytes(pk.build_read_channel(2))), 0.0, 8.0)
        assert _feed_all(r, mixed) == frame
        assert r.ack_frames == 4

    def test_frame_for_another_channel_is_stale(self):
        r = Reassembler()
        r.start(expected_reply(bytes(pk.build_read_channel(2))), 0.0, 8.0)
        assert _feed_all(r, _chunks(_fx_frame(5), 20)) is None
        assert r.stale_frames == 1
        # the right frame still completes afterwards
        assert _feed_all(r, _chunks(_fx_frame(2), 20)) == _fx_frame(2)

    def test_other_dlen_is_stale(self):
        r = Reassembler()
        r.start(expected_reply(bytes(pk.build_read_channel(1))), 0.0, 8.0)
        assert _feed_all(r, _chunks(_fx_frame(0), 20)) is None  # master dlen for a CH1 read
        assert r.stale_frames == 1

    def test_write_echo_is_discarded_and_counted(self):
        echo = bytes(pk.build_write_master_volume(-10.0))[:12]
        r = Reassembler()
        r.start(expected_reply(bytes(pk.build_read_channel(1))), 0.0, 8.0)
        got = _feed_all(r, [echo, *_chunks(_fx_frame(1), 20)])
        assert got == _fx_frame(1)
        assert r.stale_frames == 1

    def test_write_expectation_accepts_no_frame(self):
        r = Reassembler()
        r.start(expected_reply(bytes(pk.build_mute(1, True))), 0.0, 8.0)
        assert _feed_all(r, [b"\xee\xbb", bytes(pk.build_mute(1, True))[:9]]) is None
        assert r.stale_frames == 1

    def test_junk_before_magic_resyncs(self):
        r = Reassembler()
        r.start(expected_reply(bytes(pk.build_read_channel(3))), 0.0, 8.0)
        chunks = [b"\x01\x02\x03", *_chunks(_fx_frame(3), 20)]
        assert _feed_all(r, chunks) == _fx_frame(3)
        assert r.resyncs >= 1

    def test_duplicated_chunk_fails_trailer(self):
        chunks = _chunks(_fx_frame(3), 20)
        dup = [*chunks[:4], chunks[3], *chunks[4:]]
        r = Reassembler()
        r.start(expected_reply(bytes(pk.build_read_channel(3))), 0.0, 8.0)
        got = _feed_all(r, dup)
        assert got is not None
        assert not channel_trailer_ok(got)

    def test_expired(self):
        r = Reassembler()
        assert not r.expired(100.0)  # nothing expected
        r.start(expected_reply(bytes(pk.build_read_channel(3))), 10.0, 8.0)
        r.feed(_chunks(_fx_frame(3), 20)[0], 11.0)
        assert not r.expired(17.9)
        assert r.expired(18.0)
        assert r.partial_bytes == 20

    def test_start_discards_previous_partial(self):
        r = Reassembler()
        r.start(expected_reply(bytes(pk.build_read_channel(3))), 0.0, 8.0)
        r.feed(_chunks(_fx_frame(3), 20)[0], 0.0)
        r.start(expected_reply(bytes(pk.build_read_channel(4))), 1.0, 8.0)
        assert _feed_all(r, _chunks(_fx_frame(4), 20)) == _fx_frame(4)
