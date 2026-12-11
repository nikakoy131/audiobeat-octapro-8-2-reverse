"""Offline tests for the in-memory fake amplifier (octapro.transport.fake)."""

import importlib.resources
import json

import pytest

from octapro.protocol import packet as P
from octapro.protocol.channel import parse_channel_block, parse_master_block
from octapro.protocol.constants import KEEPALIVE_INTERVAL_S
from octapro.protocol.packet import parse_keepalive_knob_vol, parse_keepalive_source
from octapro.transport.fake import FakeTransport


@pytest.fixture
def t():
    with FakeTransport() as tr:
        yield tr


def _read(t, ch):
    resp = t.transact(bytes(P.build_read_channel(ch)))
    return resp[8:]


def test_fixture_is_package_data_with_256_byte_entries():
    res = importlib.resources.files("octapro.transport").joinpath("fake_device.json")
    data = json.loads(res.read_text())
    assert len(bytes.fromhex(data["session_open_ack"])) == 256
    assert len(bytes.fromhex(data["keepalive"])) == 256
    assert sorted(map(int, data["read_blocks"])) == list(range(11))
    assert all(len(bytes.fromhex(v)) == 256 for v in data["read_blocks"].values())


def test_session_open_is_acked_and_recorded(t):
    assert t.sent[0] == bytes(P.build_session_open())  # open() sent it
    resp = t.transact(bytes(P.build_session_open()))
    assert len(resp) == 256 and resp[2:4] == b"\xee\xbb"


def test_keepalive_parses(t):
    resp = t.transact(bytes(P.build_keepalive()))
    vol, ok = parse_keepalive_knob_vol(resp)
    assert ok and -60.0 <= vol <= 6.0
    assert parse_keepalive_source(resp) in (0, 1, 2, 3)


def test_read_blocks_ch1_to_ch10_parse(t):
    for ch in range(1, 11):
        blk = parse_channel_block(_read(t, ch), ch)
        assert len(blk.eq_bands) == 31


def test_master_block_parses(t):
    mb = parse_master_block(_read(t, 0))
    assert mb.firmware


def test_eq_band_write_is_visible_on_reread(t):
    t.transact(bytes(P.build_eq_band(1, 12, 3.0, 400, 2.0)))
    b = parse_channel_block(_read(t, 1), 1).eq_bands[11]
    assert (b.freq_hz, round(b.gain_db, 1), round(b.q, 1)) == (400.0, 3.0, 2.0)
    # other channel untouched
    other = parse_channel_block(_read(t, 2), 2).eq_bands[11]
    assert other.freq_hz != 400.0 or other.gain_db != 3.0


def test_gain_mute_phase_writes(t):
    t.transact(bytes(P.build_channel_gain(3, -7.5)))
    t.transact(bytes(P.build_mute(3, True)))
    t.transact(bytes(P.build_phase(3, True)))
    blk = parse_channel_block(_read(t, 3), 3)
    assert blk.gain_db == pytest.approx(-7.5)
    assert blk.muted and blk.phase_inverted
    t.transact(bytes(P.build_mute(3, False)))
    assert not parse_channel_block(_read(t, 3), 3).muted


def test_hpf_lpf_writes(t):
    t.transact(bytes(P.build_hpf(4, 80.0, 24, 2)))
    t.transact(bytes(P.build_lpf(4, 3500.0, 12, 1)))
    blk = parse_channel_block(_read(t, 4), 4)
    assert (blk.hpf_freq_hz, blk.hpf_slope_byte, blk.hpf_type_byte) == (80.0, 3, 2)
    assert (blk.lpf_freq_hz, blk.lpf_slope_byte, blk.lpf_type_byte) == (3500.0, 1, 1)


def test_master_volume_write_updates_block_and_keepalive(t):
    t.transact(bytes(P.build_write_master_volume(-12.5)))
    assert parse_master_block(_read(t, 0)).volume_db == pytest.approx(-12.5)
    vol, ok = parse_keepalive_knob_vol(t.transact(bytes(P.build_keepalive())))
    assert vol == pytest.approx(-12.5) and ok


def test_unknown_packets_get_generic_ack_and_are_recorded(t):
    pkt = bytes(P.build_source_low(1))
    resp = t.transact(pkt)
    assert resp[2:4] == b"\xee\xbb"
    assert t.sent[-1] == pkt


def test_wrong_length_asserts(t):
    with pytest.raises(AssertionError):
        t.transact(b"\x00" * 10)


def test_keepalive_interval_and_count():
    tr = FakeTransport()
    assert tr.keepalive_interval_s == KEEPALIVE_INTERVAL_S
    tr.open()
    assert tr.device_count == 1
    tr.close()




def test_delay_and_speaker_type_writes_change_the_next_read(t):
    t.transact(bytes(P.build_channel_delay(2, 3.25)))
    t.transact(bytes(P.build_speaker_type(2, 4)))
    blk = parse_channel_block(_read(t, 2), 2)
    assert blk.delay_ms == pytest.approx(3.25, abs=1e-3)
    assert blk.speaker_type_byte == 4
    other = parse_channel_block(_read(t, 3), 3)
    assert other.delay_ms != pytest.approx(3.25, abs=1e-3) or other.speaker_type_byte != 4


def test_global_writes_are_acked_and_leave_channel_blocks_alone(t):
    before = [_read(t, ch) for ch in range(1, 11)]
    for pkt in (P.build_source_low(2), P.build_source_high(1), P.build_delay_unit(2),
                P.build_link([[1, 2]]), P.build_mute(0, True)):
        assert t.transact(bytes(pkt))[2:4] == b"\xee\xbb"
    assert [_read(t, ch) for ch in range(1, 11)] == before
