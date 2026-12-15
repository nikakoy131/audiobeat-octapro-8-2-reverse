"""The uhid shim serves READ_BLOCK from the shared amp model (no /dev/uhid needed)."""

import importlib.util
from pathlib import Path

import pytest

from octapro.protocol import packet as P
from octapro.protocol.channel import parse_channel_block

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def shim_mod():
    spec = importlib.util.spec_from_file_location("uhid_shim", ROOT / "scripts" / "uhid_shim.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    spec.loader.exec_module(mod)
    return mod


def make(mod, stateless):
    shim = object.__new__(mod.UhidShim)
    table = mod.ReplayTable(mod.REPLAY_TABLE_PATH)
    shim.table = table
    shim.live = {k: bytearray(v) for k, v in table.by_sig.items()}
    shim.state = None if stateless else mod.AmpState.from_replay_table(table.by_sig)
    shim.logs = []
    shim._log = shim.logs.append
    return shim


def write_then_read(shim, wr, ch):
    shim._apply_write_effects(bytes(wr))
    shim._apply_state(bytes(wr))
    resp, matched = shim._lookup(bytes(P.build_read_channel(ch)))
    assert matched
    return parse_channel_block(resp[8:], ch)


def test_stateful_shim_reflects_writes(shim_mod):
    s = make(shim_mod, stateless=False)
    assert write_then_read(s, P.build_eq_band(2, 7, 5.0, 640.0, 2.0), 2).eq_bands[6].freq_hz == 640
    assert write_then_read(s, P.build_hpf(2, 90.0, 24, 1), 2).hpf_freq_hz == 90.0
    assert write_then_read(s, P.build_mute(2, True), 2).muted


def test_stateless_shim_keeps_static_replay(shim_mod):
    s = make(shim_mod, stateless=True)
    assert write_then_read(s, P.build_eq_band(2, 7, 5.0, 640.0, 2.0), 2).eq_bands[6].freq_hz != 640


def test_dangerous_cases_are_logged(shim_mod):
    s = make(shim_mod, stateless=False)
    s._apply_state(bytes(P.build_write_dsp(P.channel_addr(0), 0x08, 1.0, 0x80, 0x0A)))
    assert any("STATE" in line and "forced" in line for line in s.logs)


def test_served_blocks_keep_a_valid_trailer(shim_mod):
    from octapro.transport.ble_frame import channel_trailer_ok, usb_response_to_frame

    s = make(shim_mod, stateless=False)
    for wr in (P.build_channel_gain(3, -9.0), P.build_mute(5, True), P.build_hpf(2, 90.0, 24, 1)):
        s._apply_write_effects(bytes(wr))
        s._apply_state(bytes(wr))
    for ch in range(1, 11):
        resp, matched = s._lookup(bytes(P.build_read_channel(ch)))
        assert matched and channel_trailer_ok(usb_response_to_frame(resp))
