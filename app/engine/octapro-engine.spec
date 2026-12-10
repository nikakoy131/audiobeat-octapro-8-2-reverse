# PyInstaller spec for the octapro engine sidecar (one-dir). Run from the repo root:
#   uv run pyinstaller app/engine/octapro-engine.spec --distpath app/engine/dist \
#       --workpath app/engine/build        (app/engine/build.sh does this)
# ONEFILE=1 builds a single-file variant for size/start-up comparison only.
import os

onefile = os.environ.get("ONEFILE") == "1"
root = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
is_posix = os.name == "posix"

a = Analysis(
    [os.path.join(SPECPATH, "entry.py")],
    pathex=[os.path.join(root, "src")],
    binaries=[],
    datas=[(os.path.join(root, "src", "octapro", "transport", "fake_device.json"),
            os.path.join("octapro", "transport"))],
    # transports are imported lazily by the engine's factory
    hiddenimports=[
        "octapro.transport.hid",
        "octapro.transport.oshid",
        "octapro.transport.oshid_linux",
        "octapro.transport.fake",
    ],
    excludes=["bleak", "typer", "scapy", "capstone", "pefile", "pytest"],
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
