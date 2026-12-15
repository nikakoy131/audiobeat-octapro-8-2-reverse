"""Offline tests for the shared stateful amp model (octapro.transport.amp_state).

Every OUT builder is applied to the model and the decoded READ_BLOCK is compared with the
untouched originals: the requested field changes exactly, nothing else does.
"""

import json
import struct

import pytest

from octapro.protocol import packet as P
from octapro.protocol.channel import (
    BLOCK_WIRE_LEN,
    parse_channel_block,
    parse_master_block,
)
from octapro.protocol.constants import ROUTING_CROSSPOINTS
from octapro.protocol.gain import db_to_byte
from octapro.transport.amp_state import AmpState, load_fixture

HDR = 8


@pytest.fixture
def amp() -> AmpState:
    return AmpState.from_fixture(load_fixture())


@pytest.fixture
def orig() -> AmpState:
    return AmpState.from_fixture(load_fixture())


def raw(a: AmpState, ch: int) -> bytes:
    resp = a.serve(bytes(P.build_read_channel(ch)))
    assert resp is not None and len(resp) == 256
    return resp


def diff(a: AmpState, b: AmpState, ch: int) -> list[int]:
    """Data offsets (excluding the checksum-like trailer) that differ."""
    ra, rb = raw(a, ch)[HDR:], raw(b, ch)[HDR:]
    n = 134 if ch == 0 else 239
    return [i for i in range(n) if ra[i] != rb[i]]


def only(a: AmpState, b: AmpState, ch: int, allowed: set[int]) -> None:
    got = set(diff(a, b, ch))
    assert got and got <= allowed, (sorted(got), sorted(allowed))


def untouched_others(a: AmpState, b: AmpState, changed: set[int]) -> None:
    for ch in range(11):
        if ch not in changed:
            assert raw(a, ch) == raw(b, ch), f"CH{ch} changed"


def dec(a: AmpState, ch: int):
    return parse_channel_block(raw(a, ch)[HDR:], ch)


# --- goldens / framing -------------------------------------------------------------


def test_unchanged_blocks_equal_replay_table_byte_for_byte(amp):
    fx = load_fixture()
    for ch in range(11):
        assert raw(amp, ch) == bytes.fromhex(fx["read_blocks"][str(ch)])
    assert amp.serve(bytes(P.build_keepalive())) == bytes.fromhex(fx["keepalive"])


def test_trailer_rule_reproduces_every_captured_trailer(amp):
    """Recomputing the trailer on an untouched block is a no-op (fit to all 11 captures)."""
    for ch in range(11):
        before = raw(amp, ch)
        amp._refresh_trailer(ch)
        assert raw(amp, ch) == before


def test_responses_keep_framing_after_writes(amp):
    amp.apply(bytes(P.build_eq_band(2, 5, 4.0, 300, 2.0)))
    amp.apply(bytes(P.build_write_master_volume(-20.0)))
    for ch in range(11):
        r = raw(amp, ch)
        assert r[2:4] == b"\xe0\xa2" and r[6] == 0xB0 and r[7] == ch
        assert r[0] == (0xF6 if ch else 0x8D)
    ka = amp.serve(bytes(P.build_keepalive()))
    assert ka is not None
    vol, ok = P.parse_keepalive_knob_vol(ka)
    assert ok and vol == pytest.approx(-20.0)


def test_serve_ignores_non_read_packets(amp):
    assert amp.serve(bytes(P.build_mute(1, True))) is None
    assert amp.serve(bytes(P.build_session_open())) is None


# --- per-builder round trips --------------------------------------------------------


@pytest.mark.parametrize("band", range(1, 32))
def test_eq_band_roundtrip_all_bands(amp, orig, band):
    amp.apply(bytes(P.build_eq_band(3, band, -4.5, 777.0, 2.3)))
    b = dec(amp, 3).eq_bands[band - 1]
    assert (b.freq_hz, round(b.gain_db, 1), b.q_byte) == (777.0, -4.5, 23)
    assert b.gain_byte == db_to_byte(-4.5)
    off = 53 + (band - 1) * 6
    only(amp, orig, 3, set(range(off, off + 6)))
    untouched_others(amp, orig, {3})


@pytest.mark.parametrize("gain", [-12.0, -0.1, 0.0, 0.1, 12.0])
def test_eq_gain_extremes(amp, gain):
    amp.apply(bytes(P.build_eq_band(1, 16, gain, 1000.0, 1.0)))
    assert round(dec(amp, 1).eq_bands[15].gain_db, 1) == gain


@pytest.mark.parametrize(
    ("builder", "fields"),
    [
        (P.build_hpf, (39, 43, 44)),
        (P.build_lpf, (45, 49, 50)),
    ],
)
@pytest.mark.parametrize(("slope", "ftype"), [(6, 0), (24, 1), (48, 2)])
def test_filters(amp, orig, builder, fields, slope, ftype):
    amp.apply(bytes(builder(5, 123.0, slope, ftype)))
    d = dec(amp, 5)
    if fields[0] == 39:
        got = (d.hpf_freq_hz, d.hpf_slope_byte, d.hpf_type_byte)
    else:
        got = (d.lpf_freq_hz, d.lpf_slope_byte, d.lpf_type_byte)
    assert got == (123.0, slope // 6 - 1, ftype)
    only(amp, orig, 5, set(range(fields[0], fields[0] + 6)))
    untouched_others(amp, orig, {5})


def test_fader_and_delay(amp, orig):
    amp.apply(bytes(P.build_channel_gain(4, -17.25)))
    only(amp, orig, 4, set(range(31, 35)))
    assert dec(amp, 4).gain_db == pytest.approx(-17.25)
    amp.apply(bytes(P.build_channel_delay(4, 3.5)))
    assert dec(amp, 4).delay_ms == pytest.approx(3.5)
    assert dec(amp, 4).gain_db == pytest.approx(-17.25)
    untouched_others(amp, orig, {4})


def test_mute_phase_flags(amp, orig):
    amp.apply(bytes(P.build_mute(6, True)))
    only(amp, orig, 6, {29})
    d = dec(amp, 6)
    assert d.muted and not d.phase_inverted
    amp.apply(bytes(P.build_phase(6, True)))
    d = dec(amp, 6)
    assert d.muted and d.phase_inverted
    amp.apply(bytes(P.build_mute(6, False)))
    amp.apply(bytes(P.build_phase(6, False)))
    assert raw(amp, 6) == raw(orig, 6)
    untouched_others(amp, orig, {6})


def test_speaker_type_keeps_the_stored_filters(amp):
    """The vendor amp's behaviour is unverified: the emulator records only the speaker byte.

    The original app shows table frequencies after a speaker-type change but sends no filter
    packet; whether the amp applies the table itself needs hardware (PROTOCOL.md "Speaker type").
    """
    amp.apply(bytes(P.build_hpf(2, 123.0, 36, 1)))
    before = dec(amp, 2)
    amp.apply(bytes(P.build_speaker_type(2, 1)))
    after = dec(amp, 2)
    for d in (before, after):
        assert (d.hpf_freq_hz, d.hpf_slope_byte, d.hpf_type_byte) == (123.0, 5, 1)


def test_speaker_type(amp, orig):
    for code in range(1, 7):
        amp.apply(bytes(P.build_speaker_type(2, code)))
        assert dec(amp, 2).speaker_type_byte == code
    assert diff(amp, orig, 2) in ([], [52])
    untouched_others(amp, orig, {2})


def test_routing_row(amp, orig):
    cur = P.routing_row_from_block(raw(amp, 3)[HDR:])
    amp.apply(bytes(P.build_routing_row(3, cur, {"LL-3": 40, "USB-L": 100, "HL-1": 7})))
    levels = P.routing_levels(P.routing_row_from_block(raw(amp, 3)[HDR:]))
    assert levels["LL-3"] == 40 and levels["USB-L"] == 100 and levels["HL-1"] == 7
    # mute/phase bytes (29, 30) are not part of the row
    only(amp, orig, 3, {ROUTING_CROSSPOINTS[n] - 6 for n in ("LL-3", "USB-L", "HL-1")})
    untouched_others(amp, orig, {3})


def test_eq_reset_one_and_all(amp, orig):
    for ch in (1, 2):
        amp.apply(bytes(P.build_eq_band(ch, 10, 6.0, 500.0, 1.0)))
        amp.apply(bytes(P.build_eq_band(ch, 20, -6.0, 2000.0, 1.0)))
    amp.apply(bytes(P.build_eq_reset(1)))
    assert all(b.gain_byte == 0x78 for b in dec(amp, 1).eq_bands)
    assert dec(amp, 2).eq_bands[9].gain_db == pytest.approx(6.0)
    amp.apply(bytes(P.build_eq_reset(P.EQ_RESET_ALL)))
    for ch in range(1, 11):
        assert all(b.gain_byte == 0x78 for b in dec(amp, ch).eq_bands)
    # frequencies/Q left alone (only gains are documented to reset)
    assert dec(amp, 2).eq_bands[9].freq_hz == 500.0


def test_master_volume_and_noise_gate(amp, orig):
    amp.apply(bytes(P.build_write_master_volume(-33.5)))
    assert parse_master_block(raw(amp, 0)[HDR:]).volume_db == pytest.approx(-33.5)
    only(amp, orig, 0, set(range(9, 13)))
    amp.apply(bytes(P.build_noise_gate_set(-70.0)))
    assert parse_master_block(raw(amp, 0)[HDR:]).noise_gate_db == pytest.approx(-70.0)
    untouched_others(amp, orig, {0})


def test_master_trailer_tracks_changes(amp):
    t0 = raw(amp, 0)[HDR + 134]
    amp.apply(bytes(P.build_preset_recall(1)))  # [7] 2 -> 1
    assert raw(amp, 0)[HDR + 134] == (t0 - 1) & 0xFF


def test_source_low_updates_keepalive_and_volume_is_per_source(amp):
    for code in range(4):
        amp.apply(bytes(P.build_source_low(code)))
        ka = amp.serve(bytes(P.build_keepalive()))
        assert ka is not None and P.parse_keepalive_source(ka) == code
    amp.apply(bytes(P.build_source_low(1)))
    amp.apply(bytes(P.build_write_master_volume(-10.0)))
    amp.apply(bytes(P.build_source_low(2)))
    ka = amp.serve(bytes(P.build_keepalive()))
    assert ka is not None
    assert P.parse_keepalive_knob_vol(ka)[0] != -10.0
    amp.apply(bytes(P.build_source_low(1)))
    ka = amp.serve(bytes(P.build_keepalive()))
    assert ka is not None
    vol, ok = P.parse_keepalive_knob_vol(ka)
    assert vol == pytest.approx(-10.0) and ok
    assert parse_master_block(raw(amp, 0)[HDR:]).volume_db == pytest.approx(-10.0)


def test_preset_save_change_recall_restores(amp, orig):
    amp.apply(bytes(P.build_eq_band(1, 5, 3.0, 200.0, 1.5)))
    amp.apply(bytes(P.build_channel_gain(1, -9.0)))
    amp.apply(bytes(P.build_preset_save(3)))
    assert parse_master_block(raw(amp, 0)[HDR:]).preset_slot == 3
    saved = [raw(amp, ch) for ch in range(1, 11)]
    amp.apply(bytes(P.build_eq_band(1, 5, -3.0, 900.0, 4.0)))
    amp.apply(bytes(P.build_mute(7, True)))
    amp.apply(bytes(P.build_preset_save(4)))
    amp.apply(bytes(P.build_preset_recall(3)))
    assert [raw(amp, ch) for ch in range(1, 11)] == saved
    assert parse_master_block(raw(amp, 0)[HDR:]).preset_slot == 3


def test_preset_recall_of_unsaved_slot_gives_seed_state(amp, orig):
    amp.apply(bytes(P.build_channel_gain(2, -20.0)))
    amp.apply(bytes(P.build_preset_recall(5)))
    for ch in range(1, 11):
        assert raw(amp, ch)[HDR : HDR + 239] == raw(orig, ch)[HDR : HDR + 239]


# --- state the amp does not report back (kept internally for tests only) ------------


def test_unreported_state_is_internal_and_does_not_touch_blocks(amp, orig):
    amp.apply(bytes(P.build_eq_pass(2, True)))
    amp.apply(bytes(P.build_mute(0, True)))
    amp.apply(bytes(P.build_source_high(1)))
    amp.apply(bytes(P.build_link([[1, 2]])))
    amp.apply(bytes(P.build_bridge(True)))
    amp.apply(bytes(P.build_delay_unit(2)))
    amp.apply(bytes(P.build_sensitivity(2)))
    amp.apply(bytes(P.build_noise_gate_onoff(False)))
    untouched_others(amp, orig, set())
    i = amp.internal
    assert i.eq_bypass[2] is True and i.master_mute is True and i.high_source == 1
    assert i.delay_unit == 2 and i.sensitivity == 2 and i.noise_gate_on is False
    assert i.link_table[0] == 0b11 and i.bridge_table[6] == 0b11000000
    amp.apply(bytes(P.build_eq_pass(2, False)))
    assert i.eq_bypass[2] is False
    amp.apply(bytes(P.build_link_reset()))
    assert i.link_table[0] == 1


# --- dangerous cases ---------------------------------------------------------------


def test_cmd_0a_to_ch0_only_switches_source_to_high_level(amp, orig):
    amp.apply(bytes(P.build_source_low(2)))
    pkt = bytearray(P.build_write_dsp(P.channel_addr(0), 0x08, 1000.0, 0x80, 0x0A))
    amp.apply(bytes(pkt))
    ka = amp.serve(bytes(P.build_keepalive()))
    assert ka is not None and P.parse_keepalive_source(ka) == 0
    for ch in range(1, 11):
        assert raw(amp, ch) == raw(orig, ch)


def test_factory_reset_restores_seed_state(amp, orig):
    amp.apply(bytes(P.build_eq_band(1, 5, 3.0, 200.0, 1.5)))
    amp.apply(bytes(P.build_write_master_volume(-5.0)))
    amp.apply(bytes(P.build_source_low(3)))
    amp.apply(bytes(P.build_preset_save(1)))
    pkt = bytearray(P.build_session_open())
    pkt[6], pkt[7] = 0x01, 0xCC
    pkt[8] = P.compute_checksum(pkt)
    effects = amp.apply(bytes(pkt))
    assert any("factory reset" in e.lower() for e in effects)
    for ch in range(11):
        assert raw(amp, ch) == raw(orig, ch)
    assert amp.serve(bytes(P.build_keepalive())) == orig.serve(bytes(P.build_keepalive()))


def test_channel_flag_at_master_address_is_not_a_mute(amp, orig):
    pkt = bytearray(P.build_session_open())
    pkt[6], pkt[7] = 0x01, 0x01  # selector 0x01 byte 1 at 0x00b7: not 0xcc -> ignored
    pkt[8] = P.compute_checksum(pkt)
    assert amp.apply(bytes(pkt)) == []
    untouched_others(amp, orig, set())


def test_session_open_and_junk_are_ignored(amp, orig):
    assert amp.apply(bytes(P.build_session_open())) == []
    assert amp.apply(bytes(P.build_keepalive())) == []
    assert amp.apply(b"\x00" * 256) == []
    assert amp.apply(b"\xe0\xa2\x7f" + bytes(253)) == []
    untouched_others(amp, orig, set())


def test_out_of_range_values_are_ignored(amp, orig):
    pkt = bytearray(P.build_speaker_type(1, 1))
    pkt[7] = 9
    assert amp.apply(bytes(pkt)) == []
    pkt = bytearray(P.build_mute(1, True))
    pkt[7] = 5
    assert amp.apply(bytes(pkt)) == []
    untouched_others(amp, orig, set())


def test_from_replay_table_matches_fixture():
    fx = load_fixture()
    table = {"04:00b0:a515": fx["keepalive"]}
    table.update({f"05:00b0:{ch:02x}04": fx["read_blocks"][str(ch)] for ch in range(11)})
    a = AmpState.from_replay_table({k: bytes.fromhex(v) for k, v in table.items()})
    assert raw(a, 4) == bytes.fromhex(fx["read_blocks"]["4"])
    assert struct.unpack_from("<f", raw(a, 0), HDR + 9)[0] == pytest.approx(
        parse_master_block(bytes.fromhex(fx["read_blocks"]["0"])[HDR:]).volume_db
    )
    assert json.dumps(sorted(fx)) and BLOCK_WIRE_LEN == 240


# --- feature 007: trailer stays a valid checksum after every write -----------------------


def test_channel_trailer_ok_after_writes(amp):
    from octapro.transport.ble_frame import channel_trailer_ok, usb_response_to_frame

    writes = [
        P.build_channel_gain(3, -6.5),
        P.build_eq_band(2, 7, 5.0, 640.0, 2.0),
        P.build_mute(4, True),
        P.build_phase(4, True),
        P.build_hpf(5, 90.0, 24, 1),
        P.build_lpf(5, 3500.0, 24, 1),
        P.build_channel_delay(6, 2.5),
        P.build_speaker_type(7, 3),
        P.build_routing_row(8, P.routing_row_from_block(raw(amp, 8)[HDR:]), {"LL-3": 40}),
        P.build_eq_reset(2),
        P.build_preset_save(1),
        P.build_preset_recall(1),
    ]
    for w in writes:
        amp.apply(bytes(w))
        for ch in range(1, 11):
            assert channel_trailer_ok(usb_response_to_frame(raw(amp, ch))), (bytes(w)[:8], ch)
    # and a changed block really has a different trailer than the original (rule is live)
    assert raw(amp, 3) != load_fixture()["read_blocks"]["3"]


def test_channel_trailer_ok_after_all_gain_vector(amp):
    from octapro.transport.ble_frame import channel_trailer_ok, usb_response_to_frame

    amp.apply(bytes(P.build_gain_vector([-3.0] * 10)))
    for ch in range(1, 11):
        assert channel_trailer_ok(usb_response_to_frame(raw(amp, ch)))
