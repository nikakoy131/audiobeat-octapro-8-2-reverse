"""macOS Bluetooth permission text (feature 007, FR-025): one key, no entitlements."""

import json
import plistlib
from pathlib import Path

SRC_TAURI = Path(__file__).resolve().parents[1] / "app" / "tauri" / "src-tauri"


def _plist() -> dict:
    with (SRC_TAURI / "Info.plist").open("rb") as f:
        return plistlib.load(f)


def test_info_plist_parses_and_has_the_bluetooth_usage_text():
    text = _plist()["NSBluetoothAlwaysUsageDescription"]
    assert isinstance(text, str) and text.strip()
    assert "Bluetooth" in text


def test_no_other_privacy_keys():
    keys = set(_plist())
    assert keys == {"NSBluetoothAlwaysUsageDescription"}


def test_no_entitlements_file_is_referenced():
    conf = json.loads((SRC_TAURI / "tauri.conf.json").read_text())
    assert "entitlements" not in json.dumps(conf).lower()
    assert not list(SRC_TAURI.glob("*.entitlements"))
