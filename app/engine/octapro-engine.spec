# PyInstaller spec for the octapro engine sidecar (one-dir). Run from the repo root:
#   uv run pyinstaller app/engine/octapro-engine.spec --distpath app/engine/dist \
#       --workpath app/engine/build        (app/engine/build.sh does this)
# ONEFILE=1 builds a single-file variant for size/start-up comparison only.
import os
import sys

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

onefile = os.environ.get("ONEFILE") == "1"
root = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
is_posix = os.name == "posix"

# Bluetooth (feature 007): bleak picks its backend at run time, so the one of the build platform is
# collected explicitly (a lazy import PyInstaller cannot see). Windows also needs the winrt
# packages and their DLLs.
binaries = []
ble_hidden = ["octapro.transport.ble", "octapro.transport.ble_frame", "octapro.transport.linksim"]
if sys.platform.startswith("linux"):
    ble_hidden += collect_submodules("bleak.backends.bluezdbus") + collect_submodules("dbus_fast")
elif sys.platform == "darwin":
    ble_hidden += collect_submodules("bleak.backends.corebluetooth")
    for pkg in ("CoreBluetooth", "Foundation", "libdispatch", "objc"):
        ble_hidden += collect_submodules(pkg)
elif sys.platform == "win32":
    ble_hidden += collect_submodules("bleak.backends.winrt") + collect_submodules("winrt")
    binaries += collect_dynamic_libs("winrt")

# USB (feature 008): `octapro.transport.usbbackend` imports `libusb_package` lazily (invisible to
# PyInstaller), so it is a hidden import, and on macOS and Windows its libusb dylib/dll is
# collected so the app needs no Homebrew libusb or system DLL. Linux packages (deb, rpm,
# AppImage) keep using the system libusb-1.0 (pyusb's default search).
usb_hidden = []
if sys.platform in ("darwin", "win32"):
    usb_hidden = ["libusb_package"]
    binaries += collect_dynamic_libs("libusb_package")

a = Analysis(
    [os.path.join(SPECPATH, "entry.py")],
    pathex=[os.path.join(root, "src")],
    binaries=binaries,
    datas=[(os.path.join(root, "src", "octapro", "transport", "fake_device.json"),
            os.path.join("octapro", "transport"))],
    # transports are imported lazily by the engine's factory
    hiddenimports=[
        "octapro.transport.hid",
        "octapro.transport.oshid",
        "octapro.transport.oshid_linux",
        "octapro.transport.fake",
        *ble_hidden,
        *usb_hidden,
    ],
    excludes=["typer", "scapy", "capstone", "pefile", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

if onefile:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="octapro-engine",
              strip=is_posix and os.uname().sysname == "Linux", upx=False, console=True)
else:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="octapro-engine",
              strip=is_posix, upx=False, console=True)
    coll = COLLECT(exe, a.binaries, a.datas, strip=is_posix, upx=False, name="octapro-engine")
