"""USB backend selection (libusb-package first, pyusb default second) and its friendly error."""

import sys
import types

import pytest

from octapro.engine import methods, rpc
from octapro.errors import DeviceNotFound, UsbLibraryMissing
from octapro.transport import usbbackend
from octapro.transport.hid import HidTransport


def fake_pkg(backend):
    m = types.ModuleType("libusb_package")
    m.get_libusb1_backend = lambda: backend  # type: ignore[attr-defined]
    return m


def test_prefers_the_bundled_libusb(monkeypatch):
    sentinel = object()
    monkeypatch.setitem(sys.modules, "libusb_package", fake_pkg(sentinel))
    assert usbbackend.get_backend() is sentinel
    assert usbbackend.describe()["backend"] == "libusb-package"


@pytest.mark.parametrize("pkg", [None, "nobackend"])
def test_falls_back_to_pyusb_default_search(monkeypatch, pkg):
    monkeypatch.setitem(sys.modules, "libusb_package", None if pkg is None else fake_pkg(None))
    assert usbbackend.get_backend() is None  # None = let pyusb search the system
    monkeypatch.setattr(usbbackend, "_system_backend", lambda: object())
    assert usbbackend.describe() == {"available": True, "backend": "system", "error": None}


def test_describe_when_nothing_loads(monkeypatch):
    monkeypatch.setitem(sys.modules, "libusb_package", None)
    monkeypatch.setattr(usbbackend, "_system_backend", lambda: None)
    d = usbbackend.describe()
    assert d["available"] is False and d["backend"] is None and "libusb" in d["error"]


def test_open_passes_the_backend_and_reports_no_device(monkeypatch):
    import usb.core

    seen = {}

    def find(**kw):
        seen.update(kw)
        return []

    sentinel = object()
    monkeypatch.setitem(sys.modules, "libusb_package", fake_pkg(sentinel))
    monkeypatch.setattr(usb.core, "find", find)
    with pytest.raises(DeviceNotFound):
        HidTransport().open()
    assert seen["backend"] is sentinel and seen["find_all"] is True


def test_open_without_any_libusb_is_a_distinct_error(monkeypatch):
    import usb.core

    def find(**kw):
        raise usb.core.NoBackendError("No backend available")

    monkeypatch.setitem(sys.modules, "libusb_package", None)
    monkeypatch.setattr(usb.core, "find", find)
    with pytest.raises(UsbLibraryMissing) as ei:
        HidTransport().open()
    assert "libusb" in str(ei.value)


def test_engine_maps_it_to_its_own_code():
    err = methods.map_exception(UsbLibraryMissing("libusb not found"))
    assert err.code == rpc.USB_LIBRARY_MISSING == -32014
    assert err.message == "USB_LIBRARY_MISSING"
    assert err.data == {"detail": "libusb not found"}


def test_hello_reports_the_usb_backend(monkeypatch):
    monkeypatch.setattr(methods.usbbackend, "describe",
                        lambda: {"available": True, "backend": "libusb-package", "error": None})
    import io

    core = methods.EngineCore(rpc.MessageWriter(io.StringIO()), threaded=False)
    assert core.call("engine.hello", {})["usb"]["backend"] == "libusb-package"
