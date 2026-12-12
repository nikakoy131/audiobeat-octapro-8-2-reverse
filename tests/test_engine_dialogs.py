"""Engine additions for the dialogs (specs/003-app-dialogs/contracts/engine-api.md), fake amp."""

import hashlib
import io
import json
from pathlib import Path

import pytest

from octapro.engine import rpc
from octapro.engine.methods import EngineCore
from octapro.protocol import packet as P
from octapro.protocol.dat import parse_dat
from octapro.transport.fake import FakeTransport

NEW_METHODS = {
    "routing.set", "bridge.set", "preset.save", "preset.recall", "preset.export",
    "preset.import", "sensitivity.set", "noise_gate.measure", "noise_gate.set_threshold",
    "noise_gate.set_enabled",
}


class FlakyFake(FakeTransport):
    """Fails every transact after `fail_after` write packets have been accepted."""

    def __init__(self, device_index: int = 0) -> None:
        super().__init__(device_index)
        self.fail_after: int | None = None
        self.writes = 0

    def transact(self, payload: bytes) -> bytes:
        is_read = payload[2] == 0x04 or (payload[2] == 0x05 and payload[6] == 0x04)
        if self.fail_after is not None and not is_read:
            if self.writes >= self.fail_after:
                raise OSError("link lost")
            self.writes += 1
        return super().transact(payload)


class H:
    def __init__(self) -> None:
        self.out = io.StringIO()
        self.fake: FlakyFake | None = None

        def factory(kind, index):
            self.fake = FlakyFake(index)
            return self.fake

        self.core = EngineCore(rpc.MessageWriter(self.out), factory)

    def call(self, method, **params):
        return self.core.call(method, params)

    def events(self):
        return [json.loads(x) for x in self.out.getvalue().splitlines()]


@pytest.fixture
def hc():
    h = H()
    h.call("device.connect", transport="fake")
    yield h
    h.core.close()


@pytest.fixture
def hd():
    return H()  # never connected


def err(h, method, **params):
    with pytest.raises(rpc.RpcError) as ei:
        h.call(method, **params)
    return ei.value


def hx(b):
    return bytes(b).ljust(256, b"\x00").hex()


# --- hello, channel.read routing ----------------------------------------------------------

def test_hello_lists_new_methods_and_nothing_dangerous(hd):
    methods = set(hd.call("engine.hello")["methods"])
    assert NEW_METHODS <= methods
    for m in methods:
        assert not any(w in m for w in ("factory", "firmware", "raw", "probe", "upgrade")), m


def test_channel_read_includes_routing(hc):
    for ch in (1, 5, 10):
        st = hc.call("channel.read", ch=ch)
        block = hc.core._read_block(ch)
        row = P.routing_row_from_block(block)
        assert st["routing"] == {"row_hex": row.hex(), "levels": P.routing_levels(row)}
        assert len(st["routing"]["row_hex"]) == 58
    allr = hc.call("channel.read_all")["channels"]
    assert all("routing" in c for c in allr)


# --- routing.set --------------------------------------------------------------------------

def test_routing_set_is_read_modify_write(hc):
    row = P.routing_row_from_block(hc.core._read_block(3))
    want = P.build_routing_row(3, row, {"HL-3": 40})
    dry = hc.call("routing.set", ch=3, changes={"HL-3": 40}, dry_run=True)
    assert dry["sent"] is False and dry["packet_hex"] == hx(want)
    assert dry["applied"]["levels"]["HL-3"] == 40 and dry["applied"]["ch"] == 3
    assert dry["applied"]["row_hex"] == bytes(want[6:35]).hex()
    res = hc.call("routing.set", ch=3, changes={"HL-3": 40})
    assert res["sent"] is True and res["packet_hex"] == hx(want)
    assert hc.call("channel.read", ch=3)["routing"]["levels"]["HL-3"] == 40


def test_routing_set_needs_connection_even_dry(hd):
    assert err(hd, "routing.set", ch=1, changes={"HL-1": 1}, dry_run=True).code == rpc.NOT_CONNECTED


@pytest.mark.parametrize("ch,changes", [(1, {"XX-1": 5}), (1, {"HL-1": 101}), (1, {"HL-1": -1}),
                                        (1, {})])
def test_routing_set_bad_values_send_nothing(hc, ch, changes):
    n = len(hc.fake.sent)
    assert err(hc, "routing.set", ch=ch, changes=changes).code == rpc.OUT_OF_RANGE
    assert len(hc.fake.sent) == n


def test_routing_set_bad_channel_is_invalid_params(hc):
    assert err(hc, "routing.set", ch=0, changes={"HL-1": 1}).code == rpc.INVALID_PARAMS
    assert err(hc, "routing.set", ch=11, changes={"HL-1": 1}).code == rpc.INVALID_PARAMS


# --- composite writes ------------------------------------------------------------------------

def test_bridge_set_sends_link_reset_then_bridge(hc):
    want = [hx(P.build_link_reset()), hx(P.build_bridge(True))]
    dry = hc.call("bridge.set", on=True, dry_run=True)
    assert dry["packets_hex"] == want and dry["packet_hex"] == want[-1] and dry["sent"] is False
    n = len(hc.fake.sent)
    res = hc.call("bridge.set", on=True)
    assert res["packets_hex"] == want and res["applied"] == {"on": True}
    assert [p.hex() for p in hc.fake.sent[n:]] == want
    assert hc.call("bridge.set", on=False, dry_run=True)["packets_hex"][1] == hx(
        P.build_bridge(False))


def test_preset_save_recall_roundtrip_and_packets(hc):
    assert hc.call("preset.save", slot=3, dry_run=True)["packet_hex"] == hx(P.build_preset_save(3))
    rec = hc.call("preset.recall", slot=3, dry_run=True)
    assert rec["packets_hex"] == [hx(P.build_preset_recall(3)), hx(P.build_link_reset())]
    g0 = hc.call("channel.read", ch=1)["gain_db"]
    hc.call("preset.save", slot=3)
    assert hc.call("master.read")["preset_slot"] == 3
    hc.call("channel.set_gain", ch=1, db=-20.0)
    assert hc.call("channel.read", ch=1)["gain_db"] == -20.0
    hc.call("preset.recall", slot=3)
    assert hc.call("channel.read", ch=1)["gain_db"] == g0


@pytest.mark.parametrize("method", ["preset.save", "preset.recall"])
def test_preset_slot_out_of_range(hc, method):
    n = len(hc.fake.sent)
    assert err(hc, method, slot=7).code == rpc.OUT_OF_RANGE
    assert err(hc, method, slot=0).code == rpc.OUT_OF_RANGE
    assert len(hc.fake.sent) == n


@pytest.mark.parametrize("level,code", [("6v", 0), ("20v", 1), ("36v", 2)])
def test_sensitivity_set(hc, level, code):
    res = hc.call("sensitivity.set", level=level, dry_run=True)
    assert res["packet_hex"] == hx(P.build_sensitivity(code))
    assert res["applied"] == {"level": level, "code": code}
    assert hc.call("sensitivity.set", level=level)["sent"] is True


def test_sensitivity_unknown_level(hc):
    assert err(hc, "sensitivity.set", level="12v").code == rpc.INVALID_PARAMS


def test_noise_gate_methods(hc):
    m = hc.call("noise_gate.measure", dry_run=True)
    assert m["packet_hex"] == hx(P.build_noise_gate_get()) and m["threshold_db"] is None
    real = hc.call("noise_gate.measure")
    assert real["threshold_db"] == hc.call("master.read")["noise_gate_db"]
    s = hc.call("noise_gate.set_threshold", db=-80)
    assert s["packet_hex"] == hx(P.build_noise_gate_set(-80.0)) and s["applied"] == {"db": -80.0}
    assert hc.call("master.read")["noise_gate_db"] == -80.0
    assert hc.call("noise_gate.measure")["threshold_db"] == -80.0
    off = hc.call("noise_gate.set_enabled", on=False, dry_run=True)
    assert off["packet_hex"] == hx(P.build_noise_gate_onoff(False))
    assert err(hc, "noise_gate.set_threshold", db=5).code == rpc.OUT_OF_RANGE
    assert err(hc, "noise_gate.set_threshold", db=-100.5).code == rpc.OUT_OF_RANGE


def test_eq_reset_all_and_validation(hc):
    res = hc.call("eq.reset", all=True, dry_run=True)
    assert res["packet_hex"] == hx(P.build_eq_reset(P.EQ_RESET_ALL))
    assert hc.call("eq.reset", ch=2, dry_run=True)["packet_hex"] == hx(P.build_eq_reset(2))
    assert err(hc, "eq.reset").code == rpc.INVALID_PARAMS
    assert err(hc, "eq.reset", ch=2, all=True).code == rpc.INVALID_PARAMS


# --- files ----------------------------------------------------------------------------------

def test_preset_export_then_import(hc, tmp_path: Path):
    path = tmp_path / "p.dat"
    res = hc.call("preset.export", path=str(path))
    assert res == {"path": str(path), "bytes": 2387, "channels": 10}
    assert len(path.read_bytes()) == 2387
    preset = parse_dat(path)
    from octapro.commands.preset_io import dat_channel_packets

    pk = [p for ch in preset.channels for _, p in dat_channel_packets(ch)]
    dry = hc.call("preset.import", path=str(path), dry_run=True)
    assert dry["sent"] is False and dry["packet_count"] == len(pk)
    assert dry["digest"] == hashlib.sha256(b"".join(pk)).hexdigest()
    assert dry["channels"] == list(range(1, 11)) and isinstance(dry["skipped"], list)


def test_preset_import_sends_and_reports_progress(hc, tmp_path: Path):
    path = tmp_path / "p.dat"
    hc.call("preset.export", path=str(path))
    hc.call("events.subscribe", topics=["progress"])
    n = len(hc.fake.sent)
    res = hc.call("preset.import", path=str(path))
    assert res["sent"] is True
    assert len(hc.fake.sent) - n == res["packet_count"]
    prog = [e["params"] for e in hc.events() if e["method"] == "event.progress"]
    assert prog and prog[-1] == {"op": "preset.import", "done": res["packet_count"],
                                 "total": res["packet_count"]}
    assert [p["done"] for p in prog[:-1]] == [10 * (i + 1) for i in range(len(prog) - 1)]


def test_preset_import_no_progress_without_subscription(hc, tmp_path: Path):
    path = tmp_path / "p.dat"
    hc.call("preset.export", path=str(path))
    hc.call("preset.import", path=str(path))
    assert not [e for e in hc.events() if e["method"] == "event.progress"]


def test_file_errors(hc, tmp_path: Path):
    n = len(hc.fake.sent)
    assert err(hc, "preset.import", path=str(tmp_path / "missing.dat")).code == -32009
    short = tmp_path / "short.dat"
    short.write_bytes(b"US002" + b"\x00" * 10)
    assert err(hc, "preset.import", path=str(short)).code == -32009
    assert err(hc, "preset.export", path="relative.dat").code == -32009
    assert err(hc, "preset.export", path=str(tmp_path / "no" / "dir" / "x.dat")).code == -32009
    assert len(hc.fake.sent) == n  # no packet for any failed file call


def test_export_needs_connection_and_writes_no_file(hd, tmp_path: Path):
    path = tmp_path / "x.dat"
    assert err(hd, "preset.export", path=str(path)).code == rpc.NOT_CONNECTED
    assert not path.exists()


# --- partial failure ------------------------------------------------------------------------

def test_import_partial_failure_reports_sent_count(hc, tmp_path: Path):
    path = tmp_path / "p.dat"
    hc.call("preset.export", path=str(path))
    hc.fake.fail_after = hc.fake.writes + 5
    e = err(hc, "preset.import", path=str(path))
    assert e.code == rpc.TRANSPORT_ERROR and e.data["sent_count"] == 5


def test_bridge_and_recall_partial_failure(hc):
    for method, kw in (("bridge.set", {"on": True}), ("preset.recall", {"slot": 2})):
        hc.fake.fail_after = hc.fake.writes + 1
        e = err(hc, method, **kw)
        assert e.code == rpc.TRANSPORT_ERROR and e.data["sent_count"] == 1, method
        hc.fake.fail_after = None
