"""Static checks of the PyInstaller spec for the engine (feature 007, FR-024)."""

import re
from pathlib import Path

SPEC = Path(__file__).resolve().parents[1] / "app" / "engine" / "octapro-engine.spec"


def text() -> str:
    return SPEC.read_text(encoding="utf-8")


def excludes() -> str:
    m = re.search(r"excludes=\[([^\]]*)\]", text())
    assert m, "no excludes list"
    return m.group(1)


def test_bleak_is_no_longer_excluded():
    assert "bleak" not in excludes()
    # the other research-only libraries stay out of the bundle
    for name in ("typer", "scapy", "capstone", "pefile", "pytest"):
        assert f'"{name}"' in excludes(), name


def test_ble_modules_are_hidden_imports():
    t = text()
    mods = ("octapro.transport.ble", "octapro.transport.ble_frame", "octapro.transport.linksim")
    for mod in mods:
        assert f'"{mod}"' in t, mod


def test_platform_backends_are_collected():
    t = text()
    assert 'collect_submodules("bleak.backends.bluezdbus")' in t
    assert 'collect_submodules("bleak.backends.corebluetooth")' in t
    assert 'collect_submodules("bleak.backends.winrt")' in t
    assert 'collect_submodules("dbus_fast")' in t
    # one branch per platform, so each build collects only its own backend
    for plat in ('"linux"', '"darwin"', '"win32"'):
        assert f"sys.platform == {plat}" in t or f"sys.platform.startswith({plat})" in t, plat


def test_windows_collects_winrt_modules_and_dlls():
    t = text()
    assert 'collect_submodules("winrt")' in t
    assert 'collect_dynamic_libs("winrt")' in t


def test_analysis_receives_the_collected_lists():
    t = text()
    assert "*ble_hidden" in t
    assert "binaries=binaries" in t


def test_libusb_package_collected_on_macos_and_windows_only():
    t = text()
    i = t.index("usb_hidden = []")
    block = t[i: i + 300]
    assert 'sys.platform in ("darwin", "win32")' in block
    assert '"libusb_package"' in block
    assert 'collect_dynamic_libs("libusb_package")' in block
    assert "*usb_hidden" in t
