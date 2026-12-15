"""Offline tests for octapro.transport (the open_transport() factory).

Verifies transport selection without ever opening a device, and confirms
BleTransport can be constructed with `bleak` absent (its import is lazy,
deferred to open()) — so this file must pass without the `ble` extra
installed, exactly like the rest of the offline test suite.
"""

import octapro.transport as transport_mod
from octapro.protocol.constants import BLE_KEEPALIVE_INTERVAL_S, KEEPALIVE_INTERVAL_S
from octapro.transport import open_transport, resolve, set_override
from octapro.transport.ble import BleTransport
from octapro.transport.hid import HidTransport


class TestOpenTransportFactory:
    def teardown_method(self):
        set_override(None, None)  # don't leak overrides across tests

    def test_default_no_config_no_override_returns_hid(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "octapro.config.config_path", lambda: tmp_path / "no-such-config.json"
        )
        set_override(None, None)
        t = open_transport()
        assert isinstance(t, HidTransport)

    def test_override_selects_ble_without_config(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "octapro.config.config_path", lambda: tmp_path / "no-such-config.json"
        )
        set_override("ble", "AA:BB")
        t = open_transport()
        assert isinstance(t, BleTransport)
        assert t._address == "AA:BB"

    def test_override_selects_usb_and_clears_after(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            "octapro.config.config_path", lambda: tmp_path / "no-such-config.json"
        )
        set_override("usb", None)
        assert isinstance(open_transport(), HidTransport)
        set_override(None, None)
        resolved = resolve()
        assert resolved.kind == "usb"  # falls back to default, no lingering override

    def test_ble_transport_constructs_without_bleak_installed(self):
        # bleak is only imported lazily inside BleTransport.open(); merely
        # constructing the instance must not require the `ble` extra.
        t = BleTransport(address="some-address")
        assert t._address == "some-address"

    def test_keepalive_interval_is_per_transport(self):
        # A BLE round-trip is ~0.3-0.5 s, so the USB cadence would hog the
        # link; BLE must poll less often, and USB must keep the app's cadence.
        assert HidTransport.keepalive_interval_s == KEEPALIVE_INTERVAL_S
        assert BleTransport.keepalive_interval_s == BLE_KEEPALIVE_INTERVAL_S
        assert BleTransport.keepalive_interval_s > HidTransport.keepalive_interval_s

    def test_set_override_module_state(self):
        set_override("ble", "xyz")
        assert transport_mod._override_transport == "ble"
        assert transport_mod._override_address == "xyz"
        set_override(None, None)
        assert transport_mod._override_transport is None


class TestHidKind:
    def teardown_method(self):
        set_override(None, None)

    def test_override_hid_returns_hid_layer_transport(self, tmp_path, monkeypatch):
        from octapro.transport.oshid import HidLayerTransport

        monkeypatch.setattr(
            "octapro.config.config_path", lambda: tmp_path / "no-such-config.json"
        )
        set_override("hid", None)
        assert isinstance(open_transport(), HidLayerTransport)
        assert HidLayerTransport.keepalive_interval_s == KEEPALIVE_INTERVAL_S


class TestFakeKind:
    def teardown_method(self):
        set_override(None, None)

    def test_override_fake_returns_fake_transport(self, tmp_path, monkeypatch):
        from octapro.transport.fake import FakeTransport

        monkeypatch.setattr(
            "octapro.config.config_path", lambda: tmp_path / "no-such-config.json"
        )
        set_override("fake", None)
        assert isinstance(open_transport(), FakeTransport)


class TestBleSimKind:
    def teardown_method(self):
        set_override(None, None)

    def test_override_ble_sim_returns_sim_transport(self, tmp_path, monkeypatch):
        from octapro.transport.linksim import BleSimTransport

        monkeypatch.setattr(
            "octapro.config.config_path", lambda: tmp_path / "no-such-config.json"
        )
        set_override("ble-sim", None)
        assert isinstance(open_transport(), BleSimTransport)

    def test_ble_sim_is_never_saved(self, tmp_path):
        import pytest

        from octapro.config import Config, save_config

        with pytest.raises(ValueError):
            save_config(Config(transport="ble-sim"), tmp_path / "c.json")
