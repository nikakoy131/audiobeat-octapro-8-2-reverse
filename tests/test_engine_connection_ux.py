"""Feature 009 engine side: error reasons, device.list, scan dedupe and scan simulation."""

import io
import sys

import pytest

from octapro.engine import rpc
from octapro.engine.methods import EngineCore, map_exception
from octapro.errors import AdapterOff, PermissionDenied, UsbLibraryMissing
from octapro.transport.linksim import VirtualClock


def make_core(**kw):
    kw.setdefault("threaded", False)
    return EngineCore(rpc.MessageWriter(io.StringIO()), clock=VirtualClock(), **kw)


def err(core, method, **params):
    with pytest.raises(rpc.RpcError) as ei:
        core.call(method, params)
    return ei.value


# --- data.reason ----------------------------------------------------------------------------


def test_adapter_off_reason_in_data():
    e = map_exception(AdapterOff("x", reason="no_adapter"))
    assert e.code == rpc.ADAPTER_OFF
    assert e.data["reason"] == "no_adapter"


def test_permission_denied_reason_in_data():
    e = map_exception(PermissionDenied("x", reason="restricted"))
    assert e.code == rpc.PERMISSION_DENIED
    assert e.data["reason"] == "restricted"


def test_no_reason_key_when_unknown():
    assert "reason" not in map_exception(AdapterOff("x")).data


# --- device.list ----------------------------------------------------------------------------


def test_hello_lists_device_list():
    assert "device.list" in make_core().call("engine.hello", {})["methods"]


def test_device_list_fake():
    assert make_core().call("device.list", {"transport": "fake"}) == {"count": 1}


@pytest.mark.parametrize("n", [0, 2])
def test_device_list_hid_counts_nodes(monkeypatch, n):
    class Backend:
        def enumerate(self):
            return [f"/dev/hidraw{i}" for i in range(n)]

    monkeypatch.setattr("octapro.transport.oshid.default_backend", lambda: Backend())
    assert make_core().call("device.list", {"transport": "hid"}) == {"count": n}


@pytest.mark.parametrize("n", [0, 1])
def test_device_list_usb_counts_without_opening(monkeypatch, n):
    import usb.core

    calls = []

    def fake_find(**kw):
        calls.append(kw)
        return [object() for _ in range(n)]

    monkeypatch.setattr(usb.core, "find", fake_find)
    assert make_core().call("device.list", {"transport": "usb"}) == {"count": n}
    assert calls and calls[0]["find_all"] is True
    assert calls[0]["idVendor"] == 0x8888 and calls[0]["idProduct"] == 0x1234


def test_device_list_usb_library_missing(monkeypatch):
    import usb.core

    def boom(**kw):
        raise usb.core.NoBackendError("no backend")

    monkeypatch.setattr(usb.core, "find", boom)
    assert err(make_core(), "device.list", transport="usb").code == rpc.USB_LIBRARY_MISSING


def test_device_list_usb_pyusb_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "usb", None)
    monkeypatch.setitem(sys.modules, "usb.core", None)
    assert err(make_core(), "device.list", transport="usb").code == rpc.USB_LIBRARY_MISSING


@pytest.mark.parametrize("kind", ["ble", "ble-sim", "nope"])
def test_device_list_rejects_other_kinds(kind):
    assert err(make_core(), "device.list", transport=kind).code == rpc.INVALID_PARAMS


def test_device_list_missing_transport():
    assert err(make_core(), "device.list").code == rpc.INVALID_PARAMS


def test_device_list_answered_while_connected():
    core = make_core()
    core.call("device.connect", {"transport": "fake"})
    assert core.call("device.list", {"transport": "fake"}) == {"count": 1}
    assert core.call("device.status", {})["state"] == "connected"
    core.close()


def test_usb_library_missing_is_a_typed_error(monkeypatch):
    # the engine maps the typed error; nothing here opens a device
    assert map_exception(UsbLibraryMissing("x")).code == rpc.USB_LIBRARY_MISSING


# --- scan dedupe and order -----------------------------------------------------------------


def d(address, name, rssi, octapro=False):
    return {"address": address, "name": name, "rssi": rssi, "is_octapro": octapro}


def test_sort_scan_dedupes_strongest_rssi_first_non_empty_name():
    from octapro.engine.methods import sort_scan

    out = sort_scan([
        d("A", "", -80), d("A", "Phone", -60), d("A", "Other", -90),
        d("B", "AB OctaPro BLE", -79, True), d("B", "AB OctaPro BLE", -72, True),
    ])
    assert [(x["address"], x["name"], x["rssi"]) for x in out] == [
        ("B", "AB OctaPro BLE", -72), ("A", "Phone", -60)]


def test_sort_scan_order_octapro_rssi_address_and_stable():
    import itertools

    from octapro.engine.methods import sort_scan

    items = [d("C", "x", -60), d("B", "y", -60), d("A", "z", -50), d("Z", "", None),
             d("O", "AB OctaPro BLE", -90, True)]
    expect = ["O", "A", "B", "C", "Z"]
    for perm in itertools.permutations(items):
        assert [x["address"] for x in sort_scan(list(perm))] == expect


# --- ble-sim scan modes --------------------------------------------------------------------


def sim_core(mode):
    from octapro.transport.linksim import BleSimScan

    return make_core(ble_sim_scan=BleSimScan.parse(mode))


def test_scan_list_unchanged():
    from octapro.transport.linksim import SIM_SCAN

    res = make_core().call("ble.scan", {"transport": "ble-sim"})
    assert [x["address"] for x in res["devices"]] == [x["address"] for x in SIM_SCAN[:2]] + [
        SIM_SCAN[2]["address"]]


def test_scan_crowded_dedupes_to_ten():
    devs = sim_core("crowded").call("ble.scan", {"transport": "ble-sim"})["devices"]
    assert len(devs) == 10
    assert len({x["address"] for x in devs}) == 10
    assert devs[0]["is_octapro"] and devs[0]["rssi"] == -72
    assert devs[1]["name"] == "Headphones"
    unnamed = [x for x in devs if x["name"] == ""]
    assert len(unnamed) == 8
    assert next(x for x in unnamed if x["address"].endswith("53:20"))["rssi"] == -53


def test_scan_others():
    devs = sim_core("others").call("ble.scan", {"transport": "ble-sim"})["devices"]
    assert [x["name"] for x in devs] == ["Headphones", "Other device"]
    assert not any(x["is_octapro"] for x in devs)


def test_scan_empty():
    assert sim_core("empty").call("ble.scan", {"transport": "ble-sim"}) == {"devices": []}


@pytest.mark.parametrize(
    "mode,code,reason",
    [
        ("adapter_off", rpc.ADAPTER_OFF, "powered_off"),
        ("no_adapter", rpc.ADAPTER_OFF, "no_adapter"),
        ("permission_denied", rpc.PERMISSION_DENIED, "denied"),
        ("restricted", rpc.PERMISSION_DENIED, "restricted"),
        ("unavailable", rpc.BLE_UNAVAILABLE, None),
    ],
)
def test_scan_and_connect_error_modes(mode, code, reason):
    core = sim_core(mode)
    for method, params in (("ble.scan", {"transport": "ble-sim"}),
                           ("device.connect", {"transport": "ble-sim"})):
        e = err(core, method, **params)
        assert e.code == code
        assert e.data.get("reason") == reason
    assert core.call("device.status", {})["state"] == "disconnected"


@pytest.mark.parametrize("mode", ["empty", "others"])
def test_connect_not_found_modes(mode):
    assert err(sim_core(mode), "device.connect", transport="ble-sim").code == rpc.DEVICE_NOT_FOUND


@pytest.mark.parametrize("mode", ["list", "crowded"])
def test_connect_ok_modes(mode):
    core = sim_core(mode)
    assert core.call("device.connect", {"transport": "ble-sim"})["state"] == "connected"
    core.close()


def test_prompt_ms_delays_on_the_engine_clock():
    from octapro.transport.linksim import BleSimScan

    clock = VirtualClock()
    core = EngineCore(rpc.MessageWriter(io.StringIO()), clock=clock, threaded=False,
                      ble_sim_scan=BleSimScan.parse("permission_denied,prompt_ms=12000"))
    e = err(core, "ble.scan", transport="ble-sim")
    assert e.code == rpc.PERMISSION_DENIED
    assert clock.now() == pytest.approx(12.0)


def test_real_ble_scan_ignores_the_setting(monkeypatch):
    import types

    async def discover(timeout, return_adv):
        return {}

    stub = types.SimpleNamespace(BleakScanner=types.SimpleNamespace(discover=discover))
    monkeypatch.setitem(sys.modules, "bleak", stub)
    assert sim_core("permission_denied").call("ble.scan", {"transport": "ble"}) == {"devices": []}


def test_engine_exits_2_on_bad_scan_setting(monkeypatch, capsys):
    from octapro.engine.__main__ import main

    assert main(["--ble-sim-scan", "bogus"]) == 2
    assert "ble-sim-scan" in capsys.readouterr().err
    monkeypatch.setenv("OCTAPRO_BLE_SIM_SCAN", "nope")
    assert main([]) == 2
