"""Offline tests for octapro.config — no device, no filesystem outside tmp_path."""

import pytest

from octapro.config import (
    Config,
    load_config,
    resolve_transport,
    save_config,
)


class TestLoadConfig:
    def test_missing_file_returns_defaults(self, tmp_path):
        cfg = load_config(tmp_path / "does-not-exist.json")
        assert cfg.transport == "usb"
        assert cfg.ble.address is None
        assert cfg.usb.device_index == 0

    def test_corrupt_file_falls_back_to_defaults(self, tmp_path):
        p = tmp_path / "config.json"
        p.write_text("not json{{{")
        cfg = load_config(p)
        assert cfg.transport == "usb"

    def test_invalid_transport_value_falls_back_to_usb(self, tmp_path):
        p = tmp_path / "config.json"
        p.write_text('{"transport": "carrier-pigeon"}')
        cfg = load_config(p)
        assert cfg.transport == "usb"


class TestSaveLoadRoundtrip:
    def test_roundtrip(self, tmp_path):
        p = tmp_path / "sub" / "config.json"  # parent dir must be created
        cfg = Config()
        cfg.transport = "ble"
        cfg.ble.address = "AA:BB:CC:DD:EE:FF"
        cfg.ble.name = "AB OctaPro BLE"
        saved_path = save_config(cfg, p)
        assert saved_path == p
        assert p.exists()

        loaded = load_config(p)
        assert loaded.transport == "ble"
        assert loaded.ble.address == "AA:BB:CC:DD:EE:FF"
        assert loaded.ble.name == "AB OctaPro BLE"

    def test_partial_ble_block_fills_defaults(self, tmp_path):
        p = tmp_path / "config.json"
        p.write_text('{"transport": "ble", "ble": {"address": "1234"}}')
        cfg = load_config(p)
        assert cfg.ble.address == "1234"
        assert cfg.ble.name == "AB OctaPro BLE"  # default filled in


class TestResolveTransport:
    def test_default_is_usb(self, tmp_path):
        cfg = load_config(tmp_path / "missing.json")
        resolved = resolve_transport(cfg=cfg)
        assert resolved.kind == "usb"

    def test_config_selects_ble(self):
        cfg = Config(transport="ble")
        cfg.ble.address = "saved-addr"
        resolved = resolve_transport(cfg=cfg)
        assert resolved.kind == "ble"
        assert resolved.address == "saved-addr"

    def test_cli_override_beats_config(self):
        cfg = Config(transport="ble")
        cfg.ble.address = "saved-addr"
        resolved = resolve_transport(override_transport="usb", cfg=cfg)
        assert resolved.kind == "usb"

    def test_cli_address_override_beats_config(self):
        cfg = Config(transport="ble")
        cfg.ble.address = "saved-addr"
        resolved = resolve_transport(
            override_transport="ble", override_address="cli-addr", cfg=cfg
        )
        assert resolved.kind == "ble"
        assert resolved.address == "cli-addr"

    def test_ble_without_any_address_is_none(self):
        cfg = Config(transport="ble")
        resolved = resolve_transport(cfg=cfg)
        assert resolved.kind == "ble"
        assert resolved.address is None

    def test_invalid_override_raises(self):
        with pytest.raises(ValueError):
            resolve_transport(override_transport="carrier-pigeon", cfg=Config())


class TestHidAndFakeKinds:
    def test_hid_accepted_and_persisted(self, tmp_path):
        p = tmp_path / "config.json"
        save_config(Config(transport="hid"), p)
        assert load_config(p).transport == "hid"
        assert resolve_transport(cfg=load_config(p)).kind == "hid"

    def test_hid_override(self):
        assert resolve_transport(override_transport="hid", cfg=Config()).kind == "hid"

    def test_fake_only_as_override(self):
        assert resolve_transport(override_transport="fake", cfg=Config()).kind == "fake"

    def test_fake_never_saved_or_loaded(self, tmp_path):
        p = tmp_path / "config.json"
        with pytest.raises(ValueError):
            save_config(Config(transport="fake"), p)
        p.write_text('{"transport": "fake"}')
        assert load_config(p).transport == "usb"


# --- feature 007: Windows path, legacy read, app section ---------------------------------------


class TestConfigPath:
    def test_windows_uses_appdata(self, monkeypatch, tmp_path):
        from octapro import config

        monkeypatch.setattr(config.platform, "system", lambda: "Windows")
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
        assert config.config_path() == tmp_path / "Roaming" / "octapro" / "config.json"

    def test_windows_without_appdata_falls_back_under_home(self, monkeypatch, tmp_path):
        from octapro import config

        monkeypatch.setattr(config.platform, "system", lambda: "Windows")
        monkeypatch.delenv("APPDATA", raising=False)
        monkeypatch.setattr(config.Path, "home", classmethod(lambda cls: tmp_path))
        assert config.config_path() == tmp_path / "AppData" / "Roaming" / "octapro" / "config.json"

    def test_windows_reads_the_legacy_path_once_if_only_it_exists(self, monkeypatch, tmp_path):
        from octapro import config

        monkeypatch.setattr(config.platform, "system", lambda: "Windows")
        monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
        monkeypatch.setattr(config.Path, "home", classmethod(lambda cls: tmp_path))
        legacy = tmp_path / ".config" / "octapro" / "config.json"
        legacy.parent.mkdir(parents=True)
        legacy.write_text('{"transport": "ble", "ble": {"address": "00:00:5E:00:53:01"}}')
        cfg = config.load_config()
        assert cfg.transport == "ble" and cfg.ble.address == "00:00:5E:00:53:01"
        # once the new file exists it wins
        config.save_config(config.Config(transport="usb"))
        assert config.load_config().transport == "usb"

    def test_linux_and_macos_paths_unchanged(self, monkeypatch, tmp_path):
        from octapro import config

        monkeypatch.setattr(config.platform, "system", lambda: "Linux")
        monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
        assert config.config_path() == tmp_path / "octapro" / "config.json"
        monkeypatch.setattr(config.platform, "system", lambda: "Darwin")
        assert config.config_path().parts[-3:] == ("Application Support", "octapro", "config.json")


class TestAppSection:
    def test_defaults(self, tmp_path):
        cfg = load_config(tmp_path / "missing.json")
        assert cfg.app.transport == "usb"

    def test_roundtrip(self, tmp_path):
        p = tmp_path / "c.json"
        cfg = Config()
        cfg.app.transport = "ble"
        save_config(cfg, p)
        assert load_config(p).app.transport == "ble"

    def test_invalid_app_transport_falls_back(self, tmp_path):
        p = tmp_path / "c.json"
        p.write_text('{"app": {"transport": "fax"}}')
        assert load_config(p).app.transport == "usb"

    def test_unknown_keys_are_preserved(self, tmp_path):
        import json

        p = tmp_path / "c.json"
        p.write_text(json.dumps({
            "transport": "usb", "future": {"a": 1}, "app": {"transport": "ble", "zoom": 2},
        }))
        cfg = load_config(p)
        cfg.ble.address = "00:00:5E:00:53:02"
        save_config(cfg, p)
        raw = json.loads(p.read_text())
        assert raw["future"] == {"a": 1}
        assert raw["app"] == {"transport": "ble", "zoom": 2}
        assert raw["ble"]["address"] == "00:00:5E:00:53:02"

    def test_cli_transport_is_independent_of_the_app_transport(self, tmp_path):
        p = tmp_path / "c.json"
        cfg = Config(transport="ble")
        cfg.app.transport = "usb"
        save_config(cfg, p)
        loaded = load_config(p)
        assert loaded.transport == "ble" and loaded.app.transport == "usb"
