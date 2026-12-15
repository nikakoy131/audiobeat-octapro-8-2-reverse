"""Engine BLE: connect kinds, errors, scan, settings, hello.ble, link simulation switches."""

import io
import sys
import threading
import types

import pytest
from stub_bleak import ADDR, StubWorld, make_stub

from octapro import config
from octapro.engine import rpc
from octapro.engine.__main__ import main as engine_main
from octapro.engine.methods import EngineCore
from octapro.transport.linksim import LinkProfile, VirtualClock


@pytest.fixture
def cfg_path(tmp_path, monkeypatch):
    p = tmp_path / "config.json"
    monkeypatch.setattr(config, "config_path", lambda: p)
    return p


@pytest.fixture
def world(monkeypatch):
    w = StubWorld()
    monkeypatch.setitem(sys.modules, "bleak", make_stub(w))
    return w


def make_core(**kw):
    clock = VirtualClock()
    kw.setdefault("threaded", False)
    core = EngineCore(rpc.MessageWriter(io.StringIO()), clock=clock, **kw)
    return core


def err(core, method, **params):
    with pytest.raises(rpc.RpcError) as ei:
        core.call(method, params)
    return ei.value


def adv(rssi):
    return types.SimpleNamespace(rssi=rssi, local_name=None)


def dev(address, name):
    return types.SimpleNamespace(address=address, name=name)


# --- hello ------------------------------------------------------------------------------------


def test_hello_ble_unavailable_when_bleak_is_missing(monkeypatch, cfg_path):
    monkeypatch.setitem(sys.modules, "bleak", None)
    res = make_core().call("engine.hello", {})
    assert res["ble"]["available"] is False
    assert res["ble"]["backend"] is None and "bleak" in res["ble"]["error"]
    assert set(res["transports"]) == {"usb", "hid", "fake", "ble", "ble-sim"}
    assert res["link_sim"] is None


def test_hello_ble_available_with_backend(monkeypatch, cfg_path, world):
    from octapro.engine import methods

    monkeypatch.setattr(methods.importlib, "import_module", lambda name: types.ModuleType(name))
    res = make_core().call("engine.hello", {})
    assert res["ble"]["available"] is True and res["ble"]["error"] is None
    assert res["ble"]["backend"] in ("bluezdbus", "corebluetooth", "winrt")


def test_hello_reports_the_link_simulation(cfg_path):
    core = make_core(link_sim=LinkProfile.parse("latency_ms=3000,seed=7"))
    assert core.call("engine.hello", {})["link_sim"] == "latency_ms=3000,seed=7"


# --- scan -------------------------------------------------------------------------------------


def test_scan_sorts_octapro_first_then_by_signal(world, cfg_path):
    world.discovered = {
        "00:00:5E:00:53:10": (dev("00:00:5E:00:53:10", "Other"), adv(-40)),
        "00:00:5E:00:53:02": (dev("00:00:5E:00:53:02", "AB OctaPro BLE"), adv(-81)),
        "00:00:5E:00:53:01": (dev("00:00:5E:00:53:01", "AB OctaPro BLE"), adv(-58)),
        "00:00:5E:00:53:11": (dev("00:00:5E:00:53:11", None), adv(None)),
    }
    res = make_core().call("ble.scan", {"seconds": 2})
    assert [d["address"][-2:] for d in res["devices"]] == ["01", "02", "10", "11"]
    assert [d["is_octapro"] for d in res["devices"]] == [True, True, False, False]
    assert res["devices"][-1]["rssi"] is None


def test_scan_runs_off_the_request_thread(world, cfg_path):
    make_core().call("ble.scan", {})
    assert world.scan_threads and world.scan_threads[0] != threading.current_thread().name


def test_scan_param_validation(world, cfg_path):
    core = make_core()
    assert err(core, "ble.scan", seconds=0).code == rpc.INVALID_PARAMS
    assert err(core, "ble.scan", seconds=31).code == rpc.INVALID_PARAMS
    assert err(core, "ble.scan", transport="usb").code == rpc.INVALID_PARAMS


@pytest.mark.parametrize(
    "message,code",
    [("Bluetooth adapter is powered off", rpc.ADAPTER_OFF),
     ("access denied by the OS", rpc.PERMISSION_DENIED)],
)
def test_scan_errors_are_mapped(world, cfg_path, message, code):
    world.scan_error = RuntimeError(message)
    assert err(make_core(), "ble.scan").code == code


def test_scan_without_bleak_is_ble_unavailable(monkeypatch, cfg_path):
    monkeypatch.setitem(sys.modules, "bleak", None)
    assert err(make_core(), "ble.scan").code == rpc.BLE_UNAVAILABLE


def test_scan_under_ble_sim_lists_the_fixed_devices(cfg_path):
    res = make_core().call("ble.scan", {"transport": "ble-sim"})
    assert [d["address"] for d in res["devices"]] == [
        "00:00:5E:00:53:01", "00:00:5E:00:53:02", "00:00:5E:00:53:10"]


def test_scan_is_busy_while_connected_over_ble(cfg_path):
    core = make_core()
    core.call("device.connect", {"transport": "ble-sim"})
    assert err(core, "ble.scan", transport="ble-sim").code == rpc.BUSY
    core.call("device.disconnect", {})
    core.call("ble.scan", {"transport": "ble-sim"})


def test_scan_is_allowed_while_connected_over_usb(world, cfg_path):
    core = make_core()
    core.call("device.connect", {"transport": "fake"})
    assert core.call("ble.scan", {})["devices"] == []


# --- connect ----------------------------------------------------------------------------------


def test_connect_ble_with_an_explicit_address(world, cfg_path):
    core = make_core()
    res = core.call("device.connect", {"transport": "ble", "address": ADDR})
    assert res["state"] == "connected" and res["transport"] == "ble"
    assert res["address"] == ADDR and res["mtu"] == 185
    assert res["firmware"]
    assert world.clients[0].address == ADDR
    # the BLE heartbeat is a master read and never an a515
    assert core.call("link.stats", {})["transport"] == "ble"
    core._clock.advance(10.0)
    assert core.run_pending() >= 1
    sent = [w[1] for w in world.writes]
    assert not any(p[2] == 0x04 and p[6:8] == b"\x15\xa5" for p in sent)
    assert sent[-1][:8] == bytes.fromhex("e0a20500b0000400")  # master READ_BLOCK
    core.close()


def test_connect_ble_uses_the_remembered_address_then_the_name(world, cfg_path):
    config.save_config(config.Config())
    core = make_core()
    core.call("settings.set", {"ble": {"address": "00:00:5E:00:53:02"}})
    core.call("device.connect", {"transport": "ble"})
    assert world.clients[-1].address == "00:00:5E:00:53:02"
    core.call("device.disconnect", {})
    core.call("settings.set", {"ble": {"address": None}})
    world.find_result = types.SimpleNamespace(address=ADDR)
    core.call("device.connect", {"transport": "ble"})
    assert world.clients[-1].address == ADDR


@pytest.mark.parametrize(
    "message,code",
    [("Bluetooth adapter is powered off", rpc.ADAPTER_OFF),
     ("not authorized: access denied", rpc.PERMISSION_DENIED),
     ("device went away", rpc.DEVICE_NOT_FOUND)],
)
def test_connect_errors_map_to_codes(world, cfg_path, message, code):
    world.connect_error = RuntimeError(message)
    core = make_core()
    e = err(core, "device.connect", transport="ble", address=ADDR)
    assert e.code == code and "detail" in (e.data or {})
    assert core.call("device.status", {})["state"] == "disconnected"


def test_connect_without_bleak_is_ble_unavailable(monkeypatch, cfg_path):
    monkeypatch.setitem(sys.modules, "bleak", None)
    assert err(make_core(), "device.connect", transport="ble",
               address=ADDR).code == rpc.BLE_UNAVAILABLE


def test_connect_ble_name_miss_is_device_not_found(world, cfg_path):
    world.find_result = None
    assert err(make_core(), "device.connect", transport="ble").code == rpc.DEVICE_NOT_FOUND


def test_connect_ble_sim_reports_address_and_mtu(cfg_path):
    core = make_core()
    res = core.call("device.connect", {"transport": "ble-sim"})
    assert res["address"] == "00:00:5E:00:53:01" and res["mtu"] == 185
    assert core.call("link.stats", {})["simulated"] is True


def test_connect_address_must_be_a_string(cfg_path):
    assert err(make_core(), "device.connect", transport="ble-sim", address=5).code == (
        rpc.INVALID_PARAMS)


def test_a_ble_loss_callback_disconnects(world, cfg_path):
    core = make_core()
    core.call("device.connect", {"transport": "ble", "address": ADDR})
    world.clients[0].disconnected_callback(world.clients[0])
    assert core.call("device.status", {})["state"] == "disconnected"
    assert err(core, "channel.read", ch=1).code == rpc.NOT_CONNECTED


# --- settings ---------------------------------------------------------------------------------


def test_settings_roundtrip_and_cli_transport_untouched(cfg_path):
    config.save_config(config.Config(transport="hid"))
    core = make_core()
    assert core.call("settings.get", {}) == {
        "transport": "usb", "ble": {"address": None, "name": "AB OctaPro BLE"}}
    out = core.call("settings.set", {"transport": "ble", "ble": {"address": "00:00:5E:00:53:01"}})
    assert out["transport"] == "ble" and out["ble"]["address"] == "00:00:5E:00:53:01"
    assert core.call("settings.get", {}) == out
    assert config.load_config().transport == "hid"  # the CLI choice is untouched


def test_settings_set_validation(cfg_path):
    core = make_core()
    assert err(core, "settings.set", transport="fax").code == rpc.INVALID_PARAMS
    assert err(core, "settings.set", ble={"color": "red"}).code == rpc.INVALID_PARAMS
    assert err(core, "settings.set", ble={"name": ""}).code == rpc.INVALID_PARAMS
    assert err(core, "settings.set", zoom=2).code == rpc.INVALID_PARAMS


# --- link simulation --------------------------------------------------------------------------


def test_link_sim_is_refused_for_real_transports(cfg_path):
    core = make_core(link_sim=LinkProfile.parse("latency_ms=100"))
    for kind in ("usb", "ble"):
        e = err(core, "device.connect", transport=kind)
        assert e.code == rpc.FORBIDDEN
        assert e.data == {"detail": "link simulation is only allowed with fake, hid and ble-sim"}
    assert core.call("device.status", {})["state"] == "disconnected"


def test_link_sim_wraps_fake_and_ble_sim(cfg_path):
    for kind in ("fake", "ble-sim"):
        core = make_core(link_sim=LinkProfile.parse("latency_ms=400,seed=1"))
        core.call("device.connect", {"transport": kind})
        st = core.call("link.stats", {})
        assert st["simulated"] is True
        assert st["block"]["ewma_ms"] >= 400
        core.close()


def test_main_rejects_a_bad_link_sim_profile(capsys):
    assert engine_main(["--link-sim", "bogus=1"]) == 2
    assert "invalid link simulation profile" in capsys.readouterr().err


def test_main_reads_link_sim_from_the_environment(monkeypatch, capsys):
    monkeypatch.setenv("OCTAPRO_LINK_SIM", "latency_ms=-5")
    assert engine_main([]) == 2
    monkeypatch.delenv("OCTAPRO_LINK_SIM")


def test_main_link_log_file_from_the_environment(monkeypatch, tmp_path):
    import io

    from octapro.engine import __main__ as m
    from octapro.engine.linkhealth import LinkLog

    seen = {}

    class Stub:
        def __init__(self, writer, link_sim=None, ble_sim_scan=None):
            self.link_log = LinkLog()
            seen["engine"] = self

        def close(self):
            pass

    monkeypatch.setattr(m, "EngineCore", Stub)
    monkeypatch.setattr(m.rpc, "serve", lambda *a: None)
    monkeypatch.setenv("OCTAPRO_LINK_LOG", str(tmp_path / "x.log"))
    class Stream(io.StringIO):
        def reconfigure(self, **kw):
            pass

    monkeypatch.setattr(m.sys, "stdin", Stream(""))
    monkeypatch.setattr(m.sys, "stdout", Stream())
    assert m.main([]) == 0
    seen["engine"].link_log.add("hello")
    assert "hello" in (tmp_path / "x.log").read_text()
