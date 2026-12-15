"""Offline tests for every engine method against the fake transport."""

import io
import json

import pytest

from octapro.engine import rpc
from octapro.engine.methods import EngineCore
from octapro.errors import DeviceNotFound, TransportTimeout, UnsupportedTransport
from octapro.protocol import packet as P
from octapro.transport.fake import FakeTransport


class Harness:
    def __init__(self, factory=None):
        self.out = io.StringIO()
        self.fake: FakeTransport | None = None

        def default_factory(kind, index):
            self.fake = FakeTransport(index)
            return self.fake

        self.core = EngineCore(rpc.MessageWriter(self.out), factory or default_factory)

    def call(self, method, **params):
        return self.core.call(method, params)

    def events(self):
        return [json.loads(x) for x in self.out.getvalue().splitlines()]

    def connect(self, **kw):
        return self.call("device.connect", transport=kw.pop("transport", "fake"), **kw)


@pytest.fixture
def h():
    return Harness()


@pytest.fixture
def hc():
    x = Harness()
    x.connect()
    return x


def err(h, method, **params):
    with pytest.raises(rpc.RpcError) as ei:
        h.call(method, **params)
    return ei.value


# --- engine.* --------------------------------------------------------------------------------

def test_hello_lists_all_contract_methods(h):
    res = h.call("engine.hello")
    assert res["api_version"] == 2
    assert res["engine_version"]
    expected = {
        "engine.hello", "engine.shutdown", "device.connect", "device.disconnect",
        "device.status", "channel.read", "master.read", "eq.set_band", "eq.set_bypass",
        "eq.reset", "channel.set_gain", "channel.set_mute", "channel.set_phase",
        "xover.set_hpf", "xover.set_lpf", "master.set_volume", "events.subscribe",
        # feature 002 (main mixer window)
        "channel.read_all", "channel.set_delay", "channel.set_speaker_type", "channel.solo",
        "master.set_mute", "source.set_low", "source.set_high", "link.set", "delay.set_unit",
        # feature 003 (dialogs)
        "routing.set", "bridge.set", "preset.save", "preset.recall", "preset.export",
        "preset.import", "sensitivity.set", "noise_gate.measure", "noise_gate.set_threshold",
        "noise_gate.set_enabled",
        # feature 004 (additive)
        "channel.set_gains",
        # feature 007 (api 2)
        "link.stats", "link.log", "requests.cancel", "settings.get", "settings.set", "ble.scan",
        # feature 009 (additive)
        "device.list",
    }
    assert set(res["methods"]) == expected
    assert {"usb", "hid", "fake"} <= set(res["transports"])


def test_shutdown_sets_flag_and_closes(hc):
    assert hc.call("engine.shutdown") == {}
    assert hc.core.stop_requested
    assert hc.call("device.status")["state"] == "disconnected"


# --- connection state machine -------------------------------------------------------------

def test_status_before_connect(h):
    assert h.call("device.status") == {
        "state": "disconnected", "transport": None, "api_version": 2, "device_count": None}


def test_connect_events_and_result(h):
    res = h.connect()
    assert res["state"] == "connected" and res["transport"] == "fake"
    assert res["device_count"] == 1
    assert isinstance(res["firmware"], str) and res["firmware"]
    states = [e["params"]["state"] for e in h.events() if e["method"] == "event.connection"]
    assert states == ["connecting", "connected"]
    assert h.fake.sent[0] == bytes(P.build_session_open())
    st = h.call("device.status")
    assert st["state"] == "connected" and st["device_count"] == 1 and st["transport"] == "fake"


def test_connect_same_target_is_idempotent(hc):
    assert hc.connect()["state"] == "connected"


def test_connect_other_target_is_busy(hc):
    assert err(hc, "device.connect", transport="fake", device_index=1).code == rpc.BUSY
    assert err(hc, "device.connect", transport="usb").code == rpc.BUSY


def test_connect_unknown_transport_is_invalid(h):
    assert err(h, "device.connect", transport="carrier-pigeon").code == rpc.INVALID_PARAMS


def test_connect_unknown_transport_is_bad_param(h):
    e = err(h, "device.connect", transport="carrier-pigeon")
    assert e.code == rpc.INVALID_PARAMS and e.data["field"] == "transport"
    assert err(h, "device.connect").data["field"] == "transport"
    neg = err(h, "device.connect", transport="fake", device_index=-1)
    assert neg.data["field"] == "device_index"


@pytest.mark.parametrize(
    "exc, code",
    [(DeviceNotFound("none"), rpc.DEVICE_NOT_FOUND), (TransportTimeout("t"), rpc.TIMEOUT),
     (UnsupportedTransport("use --transport usb"), rpc.UNSUPPORTED_TRANSPORT),
     (OSError("x"), rpc.TRANSPORT_ERROR)],
)
def test_connect_failures_map_and_return_to_disconnected(exc, code):
    class Failing(FakeTransport):
        def open(self):
            raise exc

    x = Harness(lambda kind, i: Failing(i))
    assert err(x, "device.connect", transport="fake").code == code
    assert x.call("device.status")["state"] == "disconnected"
    states = [e["params"]["state"] for e in x.events() if e["method"] == "event.connection"]
    assert states == ["connecting", "disconnected"]


def test_disconnect(hc):
    assert hc.call("device.disconnect") == {"state": "disconnected"}
    assert hc.call("device.status")["state"] == "disconnected"
    states = [e["params"]["state"] for e in hc.events() if e["method"] == "event.connection"]
    assert states[-1] == "disconnected"
    # disconnecting twice is harmless
    assert hc.call("device.disconnect") == {"state": "disconnected"}


def test_reads_and_writes_need_connection(h):
    for method, params in [("channel.read", {"ch": 1}), ("master.read", {}),
                           ("eq.set_band",
                             {"ch": 1, "band": 1, "freq_hz": 100, "gain_db": 1, "q": 1}),
                           ("master.set_volume", {"db": -10})]:
        assert err(h, method, **params).code == rpc.NOT_CONNECTED


# --- reads ----------------------------------------------------------------------------------

def test_channel_read_shape(hc):
    res = hc.call("channel.read", ch=1)
    assert res["ch"] == 1
    assert set(res) >= {"gain_db", "delay_ms", "muted", "phase_inverted", "speaker_type",
                        "hpf", "lpf", "eq", "eq_bypass"}
    assert "raw_hex" not in res and res["eq_bypass"] is None
    assert len(res["eq"]) == 31
    first = res["eq"][0]
    assert set(first) == {"band", "freq_hz", "gain_db", "q"} and first["band"] == 1
    assert set(res["hpf"]) == {"freq_hz", "slope_db_oct", "type"}
    assert res["hpf"]["type"] in ("lr", "bessel", "butterworth")
    assert isinstance(res["hpf"]["slope_db_oct"], int)
    assert isinstance(res["muted"], bool)


def test_channel_read_include_raw(hc):
    raw = hc.call("channel.read", ch=2, include_raw=True)["raw_hex"]
    assert isinstance(raw, str) and len(raw) >= 240 * 2


def test_master_read_shape(hc):
    res = hc.call("master.read")
    assert set(res) == {"volume_db", "preset_slot", "noise_gate_db", "firmware"}
    assert res["firmware"]


@pytest.mark.parametrize("ch", [0, 11, -1, "1", 1.5, True, None])
def test_channel_read_rejects_bad_ch(hc, ch):
    n = len(hc.fake.sent)
    e = err(hc, "channel.read", ch=ch)
    assert e.code == rpc.INVALID_PARAMS and e.data["field"] == "ch"
    assert len(hc.fake.sent) == n


# --- writes ---------------------------------------------------------------------------------

def test_eq_set_band_result_and_packet(hc):
    res = hc.call("eq.set_band", ch=1, band=12, freq_hz=400, gain_db=3.04, q=2.0)
    want = bytes(P.build_eq_band(1, 12, gain_db=3.04, freq_hz=400, q=2.0))
    assert res["sent"] is True and res["packet_hex"] == want.hex() and len(want) == 256
    assert hc.fake.sent[-1] == want
    assert res["applied"] == {"ch": 1, "band": 12, "freq_hz": 400.0, "gain_db": 3.0, "q": 2.0}
    # the re-read shows it
    assert hc.call("channel.read", ch=1)["eq"][11]["freq_hz"] == 400.0


def test_eq_set_band_dry_run_works_disconnected(h):
    res = h.call("eq.set_band", ch=1, band=18, freq_hz=1000, gain_db=6.0, q=1.0, dry_run=True)
    assert res["sent"] is False
    assert res["packet_hex"].startswith("e0a20a00b70119")  # live-captured band 18 packet
    assert h.fake is None  # nothing was opened


def test_eq_out_of_range_sends_nothing(hc):
    n = len(hc.fake.sent)
    e = err(hc, "eq.set_band", ch=1, band=18, freq_hz=1000, gain_db=15, q=1.0)
    assert e.code == rpc.OUT_OF_RANGE and "outside" in e.data["message"] or e.data["message"]
    assert len(hc.fake.sent) == n


@pytest.mark.parametrize("ch", [0, 11])
def test_write_ch_out_of_param_range_sends_nothing(hc, ch):
    n = len(hc.fake.sent)
    for method, params in [
        ("eq.set_band", {"band": 1, "freq_hz": 100, "gain_db": 0, "q": 1}),
        ("eq.set_bypass", {"on": True}), ("eq.reset", {}),
        ("channel.set_gain", {"db": -3}), ("channel.set_mute", {"on": True}),
        ("channel.set_phase", {"inverted": True}),
        ("xover.set_hpf", {"freq_hz": 80, "slope_db_oct": 24, "type": "lr"}),
        ("xover.set_lpf", {"freq_hz": 80, "slope_db_oct": 24, "type": "lr"}),
    ]:
        e = err(hc, method, ch=ch, **params)
        assert e.code == rpc.INVALID_PARAMS and e.data["field"] == "ch", method
    assert len(hc.fake.sent) == n


def test_bad_param_types(hc):
    assert err(hc, "eq.set_band", ch=1, band="x", freq_hz=1, gain_db=0, q=1).data["field"] == "band"
    assert err(hc, "eq.set_band", ch=1, band=1, gain_db=0, q=1).data["field"] == "freq_hz"
    bad_gain = err(hc, "eq.set_band", ch=1, band=1, freq_hz=1, gain_db="a", q=1)
    assert bad_gain.data["field"] == "gain_db"
    assert err(hc, "channel.set_mute", ch=1, on="yes").data["field"] == "on"
    bad_type = err(hc, "xover.set_hpf", ch=1, freq_hz=80, slope_db_oct=24, type="x")
    assert bad_type.data["field"] == "type"
    assert err(hc, "eq.set_band", ch=1, band=1, freq_hz=1, gain_db=0, q=1, dry_run="no"
               ).data["field"] == "dry_run"


@pytest.mark.parametrize(
    "method, params, builder, applied",
    [
        ("eq.set_bypass", {"ch": 3, "on": True}, lambda: P.build_eq_pass(3, True),
         {"ch": 3, "on": True}),
        ("eq.reset", {"ch": 4}, lambda: P.build_eq_reset(4), {"ch": 4}),
        ("channel.set_gain", {"ch": 2, "db": -7.5}, lambda: P.build_channel_gain(2, -7.5),
         {"ch": 2, "db": -7.5}),
        ("channel.set_mute", {"ch": 3, "on": True}, lambda: P.build_mute(3, True),
         {"ch": 3, "on": True}),
        ("channel.set_phase", {"ch": 5, "inverted": True}, lambda: P.build_phase(5, True),
         {"ch": 5, "inverted": True}),
        ("xover.set_hpf", {"ch": 8, "freq_hz": 22, "slope_db_oct": 30, "type": "bessel"},
         lambda: P.build_hpf(8, 22, 30, 1),
         {"ch": 8, "freq_hz": 22.0, "slope_db_oct": 30, "type": "bessel"}),
        ("xover.set_lpf", {"ch": 8, "freq_hz": 85, "slope_db_oct": 48, "type": "butterworth"},
         lambda: P.build_lpf(8, 85, 48, 2),
         {"ch": 8, "freq_hz": 85.0, "slope_db_oct": 48, "type": "butterworth"}),
        ("master.set_volume", {"db": -12.5}, lambda: P.build_write_master_volume(-12.5),
         {"db": -12.5}),
    ],
)
def test_each_write_method(hc, method, params, builder, applied):
    res = hc.call(method, **params)
    want = bytes(builder())
    assert res == {"sent": True, "applied": applied, "packet_hex": want.hex()}
    assert hc.fake.sent[-1] == want
    dry = hc.call(method, dry_run=True, **params)
    assert dry["sent"] is False and dry["packet_hex"] == want.hex()
    assert hc.fake.sent[-1] == want  # dry run sent nothing new


def test_out_of_range_other_writes(hc):
    n = len(hc.fake.sent)
    assert err(hc, "channel.set_gain", ch=1, db=5).code == rpc.OUT_OF_RANGE
    assert err(hc, "master.set_volume", db=20).code == rpc.OUT_OF_RANGE
    assert err(hc, "xover.set_hpf", ch=1, freq_hz=10, slope_db_oct=24, type="lr"
               ).code == rpc.OUT_OF_RANGE
    assert err(hc, "xover.set_hpf", ch=1, freq_hz=100, slope_db_oct=25, type="lr"
               ).code == rpc.OUT_OF_RANGE
    assert len(hc.fake.sent) == n


def test_no_ch0_dsp_write_is_possible(hc):
    # master.set_volume is the only CH0 write; it must be a CMD 0x08, never 0x0a
    hc.call("master.set_volume", db=-3)
    assert hc.fake.sent[-1][2] == 0x08


def test_events_subscribe_returns_topics(hc):
    assert hc.call("events.subscribe", topics=["knob", "connection"]) == {
        "topics": ["knob", "connection"]}
    assert err(hc, "events.subscribe", topics=["nope"]).data["field"] == "topics"
    assert err(hc, "events.subscribe", topics="knob").data["field"] == "topics"


# --- feature 002: methods of the main mixer window ----------------------------------------------

def _hexs(b):
    return bytes(b).hex()


def test_set_delay_dry_run_matches_builder_and_works_disconnected(h):
    res = h.call("channel.set_delay", ch=2, ms=1.5, dry_run=True)
    assert res["sent"] is False and res["packet_hex"] == _hexs(P.build_channel_delay(2, 1.5))
    assert res["applied"]["ch"] == 2 and res["applied"]["ms"] == pytest.approx(1.5)


def test_set_delay_real_write_changes_next_read(hc):
    hc.call("channel.set_delay", ch=3, ms=2.0)
    assert hc.call("channel.read", ch=3)["delay_ms"] == pytest.approx(2.0, abs=1e-3)


@pytest.mark.parametrize("name,code", [("hf", 1), ("mf", 2), ("lf", 3), ("mhf", 4),
                                       ("mlf", 5), ("ff", 6)])
def test_set_speaker_type_names(h, name, code):
    res = h.call("channel.set_speaker_type", ch=5, type=name, dry_run=True)
    assert res["packet_hex"] == _hexs(P.build_speaker_type(5, code))
    assert res["applied"] == {"ch": 5, "type": name, "code": code}


def test_speaker_type_write_visible_on_read(hc):
    hc.call("channel.set_speaker_type", ch=4, type="mlf")
    assert hc.call("channel.read", ch=4)["speaker_type"] == 5


def test_solo_nine_packets_equal_helper(h):
    from octapro.commands.write import solo_packets

    for on in (True, False):
        res = h.call("channel.solo", ch=3, on=on, dry_run=True)
        expected = [p.hex() for _, p in solo_packets(3, on)]
        assert res["packets_hex"] == expected and len(expected) == 9
        assert res["packet_hex"] == expected[-1] and res["sent"] is False
        assert res["applied"]["muted_channels"] == ([1, 2, 4, 5, 6, 7, 8, 9, 10] if on else [])


def test_solo_real_write_mutes_the_others(hc):
    hc.call("channel.solo", ch=3, on=True)
    assert hc.call("channel.read", ch=1)["muted"] is True
    assert hc.call("channel.read", ch=3)["muted"] is False
    hc.call("channel.solo", ch=3, on=False)
    assert hc.call("channel.read", ch=1)["muted"] is False


def test_master_set_mute_uses_selector_0d_only(h):
    for on in (True, False):
        res = h.call("master.set_mute", on=on, dry_run=True)
        pkt = bytes.fromhex(res["packet_hex"])
        assert pkt == bytes(P.build_mute(0, on)) and pkt[4:8] == bytes([0xB7, 0x00, 0x0D, int(on)])


@pytest.mark.parametrize("name,code", [("high_level", 0), ("low_level", 1), ("optical", 2),
                                       ("usb_audio", 3)])
def test_source_low(h, name, code):
    res = h.call("source.set_low", source=name, dry_run=True)
    assert res["packet_hex"] == _hexs(P.build_source_low(code))
    assert res["applied"] == {"source": name, "code": code}


@pytest.mark.parametrize("name,code", [("bluetooth", 0), ("usb_disk", 1)])
def test_source_high(h, name, code):
    res = h.call("source.set_high", source=name, dry_run=True)
    assert res["packet_hex"] == _hexs(P.build_source_high(code))
    assert res["applied"] == {"source": name, "code": code}


@pytest.mark.parametrize("name,code", [("ms", 0), ("cm", 1), ("inch", 2)])
def test_delay_unit(h, name, code):
    res = h.call("delay.set_unit", unit=name, dry_run=True)
    assert res["packet_hex"] == _hexs(P.build_delay_unit(code))
    assert res["applied"] == {"unit": name, "code": code}


def test_link_set_groups_and_reset(h):
    res = h.call("link.set", groups=[[3, 1, 2]], dry_run=True)
    assert res["packet_hex"] == _hexs(P.build_link([[1, 2, 3]]))
    assert res["applied"] == {"groups": [[1, 2, 3]]}
    res = h.call("link.set", groups=[], dry_run=True)
    assert res["packet_hex"] == _hexs(P.build_link_reset())


def test_new_methods_range_and_param_errors(hc):
    assert err(hc, "channel.set_delay", ch=1, ms=25).code == rpc.OUT_OF_RANGE
    assert err(hc, "channel.set_delay", ch=0, ms=1).code == rpc.INVALID_PARAMS
    assert err(hc, "channel.set_speaker_type", ch=1, type="xx").code == rpc.INVALID_PARAMS
    assert err(hc, "source.set_low", source="radio").code == rpc.INVALID_PARAMS
    assert err(hc, "source.set_high", source="radio").code == rpc.INVALID_PARAMS
    assert err(hc, "delay.set_unit", unit="mile").code == rpc.INVALID_PARAMS
    assert err(hc, "link.set", groups=[[1, 2], [2, 3]]).code == rpc.OUT_OF_RANGE
    assert err(hc, "link.set", groups=[[1]]).code == rpc.OUT_OF_RANGE
    assert err(hc, "link.set", groups=[[1, 11]]).code == rpc.OUT_OF_RANGE
    assert err(hc, "link.set", groups="x").code == rpc.INVALID_PARAMS
    assert err(hc, "channel.solo", ch=0, on=True).code == rpc.INVALID_PARAMS
    assert err(hc, "master.set_mute", on="yes").code == rpc.INVALID_PARAMS


@pytest.mark.parametrize("method,params", [
    ("channel.set_delay", {"ch": 1, "ms": 1.0}),
    ("channel.set_speaker_type", {"ch": 1, "type": "hf"}),
    ("channel.solo", {"ch": 1, "on": True}),
    ("master.set_mute", {"on": True}),
    ("source.set_low", {"source": "optical"}),
    ("source.set_high", {"source": "usb_disk"}),
    ("link.set", {"groups": []}),
    ("delay.set_unit", {"unit": "cm"}),
    ("channel.read_all", {}),
])
def test_new_methods_need_a_connection_unless_dry_run(h, method, params):
    assert err(h, method, **params).code == rpc.NOT_CONNECTED


def test_read_all_equals_ten_single_reads(hc):
    allres = hc.call("channel.read_all")["channels"]
    assert [c["ch"] for c in allres] == list(range(1, 11))
    for c in allres:
        assert c == hc.call("channel.read", ch=c["ch"])
