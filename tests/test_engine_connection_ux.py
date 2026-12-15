"""Feature 009 engine side: error reasons, device.list, scan dedupe and scan simulation."""

import io
import sys
import types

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


_ = types  # (kept for later scan tests in this module)
