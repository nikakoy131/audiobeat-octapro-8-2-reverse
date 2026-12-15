"""Bytes [2:4] of every OUT packet are a little-endian length field: u16 + 4 == meaningful length.

The "CMD byte" is really the low byte of that length (PROTOCOL.md "Length field"). The
meaningful length includes the checksum byte; CMD 0x04 has no checksum (8 bytes, byte [8] is a
stale leftover) and everything beyond the meaningful length is zero padding.
"""

import pytest

from octapro.protocol import packet as p
from octapro.protocol.constants import EQ_RESET_ALL


def _samples() -> dict[str, bytes]:
    return {
        "session_open": bytes(p.build_session_open()),
        "read_master": bytes(p.build_read_channel(0)),
        "read_ch5": bytes(p.build_read_channel(5)),
        "keepalive": bytes(p.build_keepalive()),
        "noise_gate_get": bytes(p.build_noise_gate_get()),
        "write_param": bytes(p.build_write_param(0x00B0, 0x9909, csum=0x94)),
        "master_volume": bytes(p.build_write_master_volume(-10.0)),
        "gain": bytes(p.build_channel_gain(3, -6.0)),
        "delay": bytes(p.build_channel_delay(3, 1.5)),
        "hpf": bytes(p.build_hpf(2, 80.0, 24, 0)),
        "lpf": bytes(p.build_lpf(2, 3500.0, 24, 0)),
        "eq_band": bytes(p.build_eq_band(1, 5, 3.0, 1000.0, 1.0)),
        "mute": bytes(p.build_mute(4, True)),
        "phase": bytes(p.build_phase(4, True)),
        "eq_pass": bytes(p.build_eq_pass(4, True)),
        "eq_reset": bytes(p.build_eq_reset(4)),
        "eq_reset_all": bytes(p.build_eq_reset(EQ_RESET_ALL)),
        "speaker_type": bytes(p.build_speaker_type(2, 3)),
        "source_low": bytes(p.build_source_low(1)),
        "source_high": bytes(p.build_source_high(1)),
        "noise_gate_set": bytes(p.build_noise_gate_set(-60.0)),
        "noise_gate_onoff": bytes(p.build_noise_gate_onoff(True)),
        "preset_save": bytes(p.build_preset_save(2)),
        "preset_recall": bytes(p.build_preset_recall(2)),
        "routing_row": bytes(p.build_routing_row(3, bytes(29), {"LL-3": 40})),
        "link": bytes(p.build_link([[1, 2]])),
        "link_reset": bytes(p.build_link_reset()),
        "gain_vector": bytes(p.build_gain_vector([-6.0] * 10)),
        "bridge": bytes(p.build_bridge(True)),
        "sensitivity": bytes(p.build_sensitivity(1)),
        "delay_unit": bytes(p.build_delay_unit(1)),
    }


EXPECTED_LEN = {
    0x04: 8,
    0x05: 9,
    0x08: 12,
    0x0A: 14,
    0x1C: 32,
    0x20: 36,
    0x2C: 48,
}


@pytest.mark.parametrize("name,pkt", list(_samples().items()))
def test_length_field_matches_meaningful_length(name: str, pkt: bytes) -> None:
    assert len(pkt) == 256
    length = int.from_bytes(pkt[2:4], "little") + 4
    assert length == EXPECTED_LEN[pkt[2]], name
    # nothing meaningful past the length: zero padding only (CMD 0x04 byte [8] is stale)
    tail_start = max(length, 9) if pkt[2] == 0x04 else length
    assert not any(pkt[tail_start:]), name


@pytest.mark.parametrize("name,pkt", list(_samples().items()))
def test_checksum_is_the_last_meaningful_byte(name: str, pkt: bytes) -> None:
    if pkt[2] == 0x04:
        return  # no checksum
    length = int.from_bytes(pkt[2:4], "little") + 4
    csum = (sum(pkt[4 : length - 1]) - 0x20) & 0xFF
    assert pkt[length - 1] == csum, name
