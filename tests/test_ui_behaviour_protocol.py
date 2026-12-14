"""Feature 004: filter OFF range, CMD 0x2c gain vector, leader entry of the link table."""

import struct

import pytest

from octapro.engine import rpc
from octapro.protocol import packet as P
from octapro.protocol.channel import parse_channel_block
from octapro.transport.amp_state import AmpState, load_fixture

# captured from the vendor app (research.md section 5): all ten gains while CH1/CH2 are linked
APP_GAINS_PKT = bytes.fromhex(
    "e0a22c00b700c0" "000020c1" "cccccc c0".replace(" ", "") + "faff9fc0" "0000a0c0"
    "040080c0" "040080c0" + "00" * 16 + "9c"
)


def app_gains() -> list[float]:
    return list(struct.unpack_from("<10f", APP_GAINS_PKT, 7))


def test_gain_vector_matches_the_app_packet():
    gains = app_gains()
    assert gains[0] == -10.0 and abs(gains[1] + 6.4) < 1e-5
    pkt = bytes(P.build_gain_vector(gains))
    assert pkt[:48] == APP_GAINS_PKT
    assert pkt[47] == 0x9C == (sum(pkt[4:47]) - 0x20) & 0xFF
    assert len(pkt) == 256 and not any(pkt[48:])


def test_gain_vector_checksum_is_over_4_to_47():
    pkt = P.build_gain_vector([0.0] * 10)
    assert pkt[2] == 0x2C and pkt[4:6] == bytes.fromhex("b700")
    assert pkt[6] == 0xC0 and pkt[7:47] == bytes(40)
    assert pkt[47] == (sum(pkt[4:47]) - 0x20) & 0xFF


def test_gain_vector_rejects_bad_input():
    with pytest.raises(ValueError):
        P.build_gain_vector([0.0] * 9)
    with pytest.raises(ValueError):
        P.build_gain_vector([0.0] * 9 + [0.5])
    with pytest.raises(ValueError):
        P.build_gain_vector([-61.0] + [0.0] * 9)


def test_hpf_off_is_19_6_hz_and_matches_the_app():
    pkt = bytes(P.build_hpf(1, 19.6, 36, 0))
    assert pkt[7:11] == bytes.fromhex("cd cc 9c 41".replace(" ", ""))
    P.build_lpf(1, 19.6, 24, 1)
    P.build_lpf(1, 20600.0, 24, 1)
    with pytest.raises(ValueError):
        P.build_hpf(1, 19.5)
    with pytest.raises(ValueError):
        P.build_lpf(1, 20601.0)


def test_eq_frequency_minimum_and_q_maximum_follow_the_app():
    pkt = bytes(P.build_eq_band(1, 1, 0.0, 19.7, 1.0))
    assert pkt[7:11] == bytes.fromhex("9a999d41")
    with pytest.raises(ValueError):
        P.build_eq_band(1, 1, 0.0, 19.6, 1.0)
    assert P.build_eq_band(1, 1, 0.0, 1000.0, 15.0)[12] == 150
    with pytest.raises(ValueError):
        P.build_eq_band(1, 1, 0.0, 1000.0, 15.1)


def entries(pkt: bytes) -> list[int]:
    return [struct.unpack_from("<H", pkt, 7 + 2 * i)[0] for i in range(12)]


def test_link_table_puts_the_mask_in_the_leader_entry():
    # CH4 selected + tick CH1 and CH5 -> entry4 = 0x0019 (app capture)
    e = entries(bytes(P.build_link([[1, 4, 5]], leaders=[4])))
    assert e[3] == 0x19 and e[0] == 0x01 and e[4] == 0x10
    # two groups, each with its own leader
    e = entries(bytes(P.build_link([[1, 2], [4, 5]], leaders=[1, 4])))
    assert e[0] == 0x03 and e[3] == 0x18
    # group {1,2,3} led by CH2: entry1 = 0x0001, entry2 = 0x0007
    e = entries(bytes(P.build_link([[1, 2, 3]], leaders=[2])))
    assert e[0] == 0x01 and e[1] == 0x07 and e[2] == 0x04


def test_link_leader_defaults_to_the_lowest_channel_and_is_validated():
    assert bytes(P.build_link([[1, 2, 3]])) == bytes(P.build_link([[1, 2, 3]], leaders=[1]))
    with pytest.raises(ValueError):
        P.build_link([[1, 2]], leaders=[3])
    with pytest.raises(ValueError):
        P.build_link([[1, 2]], leaders=[1, 2])


def test_amp_state_applies_the_gain_vector():
    amp = AmpState.from_fixture(load_fixture())
    effects = amp.apply(APP_GAINS_PKT)
    assert effects and "gains" in effects[0]
    for ch, want in enumerate(app_gains(), start=1):
        resp = amp.serve(bytes(P.build_read_channel(ch)))
        assert resp is not None
        assert abs(parse_channel_block(resp[8:], ch).gain_db - want) < 0.01
    # byte-identical to what ten CMD 0x08 writes store
    other = AmpState.from_fixture(load_fixture())
    for ch, want in enumerate(app_gains(), start=1):
        other.apply(bytes(P.build_channel_gain(ch, min(0.0, want))))
    for ch in range(1, 11):
        assert amp.serve(bytes(P.build_read_channel(ch))) == other.serve(
            bytes(P.build_read_channel(ch)))


class H:
    def __init__(self) -> None:
        from octapro.engine.methods import EngineCore
        from octapro.transport.fake import FakeTransport

        self.core = EngineCore(None, lambda kind, i: FakeTransport(i))

    def call(self, m, **p):
        return self.core.call(m, p)


def test_engine_set_gains_dry_run_and_errors():
    h = H()
    res = h.call("channel.set_gains", gains_db=app_gains(), dry_run=True)
    assert res["packet_hex"] == APP_GAINS_PKT.hex() + "00" * (256 - 48)
    assert res["sent"] is False and len(res["applied"]["gains_db"]) == 10
    with pytest.raises(rpc.RpcError) as e:
        h.call("channel.set_gains", gains_db=[0.0] * 9, dry_run=True)
    assert e.value.code == rpc.INVALID_PARAMS
    with pytest.raises(rpc.RpcError) as e:
        h.call("channel.set_gains", gains_db=[0.0] * 9 + [5.0], dry_run=True)
    assert e.value.code == rpc.OUT_OF_RANGE


def test_engine_link_set_leaders():
    h = H()
    res = h.call("link.set", groups=[[1, 4, 5]], leaders=[4], dry_run=True)
    assert res["packet_hex"] == bytes(P.build_link([[1, 4, 5]], leaders=[4])).hex()
    assert res["applied"] == {"groups": [[1, 4, 5]], "leaders": [4]}
    with pytest.raises(rpc.RpcError) as e:
        h.call("link.set", groups=[[1, 2]], leaders=[3], dry_run=True)
    assert e.value.code == rpc.OUT_OF_RANGE
    with pytest.raises(rpc.RpcError) as e:
        h.call("link.set", groups=[[1, 2]], leaders="x", dry_run=True)
    assert e.value.code == rpc.INVALID_PARAMS
