"""app/ci/sign_macos.py: Mach-O discovery, signing order, dry run (offline, no codesign)."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "app" / "ci" / "sign_macos.py"
spec = importlib.util.spec_from_file_location("sign_macos", SCRIPT)
assert spec and spec.loader
sm = importlib.util.module_from_spec(spec)
sys.modules["sign_macos"] = sm
spec.loader.exec_module(sm)

MACHO = bytes.fromhex("cffaedfe") + b"\x00" * 32


def make_app(tmp_path: Path) -> Path:
    app = tmp_path / "OctaPro.app"
    (app / "Contents" / "MacOS").mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_text("<plist/>")
    (app / "Contents" / "MacOS" / "octapro-tauri").write_bytes(MACHO)
    eng = app / "Contents" / "Resources" / "engine"
    (eng / "_internal" / "lib-dynload").mkdir(parents=True)
    (eng / "octapro-engine").write_bytes(MACHO)
    (eng / "_internal" / "libx.dylib").write_bytes(bytes.fromhex("cafebabe") + b"\0" * 8)
    (eng / "_internal" / "lib-dynload" / "m.so").write_bytes(MACHO)
    (eng / "_internal" / "base_library.zip").write_bytes(b"PK\x03\x04")
    (eng / "_internal" / "empty").write_bytes(b"")
    (eng / "_internal" / "link").symlink_to("libx.dylib")
    return app


def test_find_macho_skips_non_code_and_symlinks_deepest_first(tmp_path):
    app = make_app(tmp_path)
    names = [p.name for p in sm.find_macho(app)]
    assert sorted(names) == ["libx.dylib", "m.so", "octapro-engine", "octapro-tauri"]
    assert names[0] == "m.so"  # deepest first
    assert names.index("libx.dylib") < names.index("octapro-engine")


def test_bundle_is_signed_last_and_ad_hoc_without_deep(tmp_path):
    app = make_app(tmp_path)
    cmds = sm.sign_commands(app)
    assert cmds[-1][-1] == str(app)
    assert "--identifier" in cmds[-1] and sm.IDENTIFIER in cmds[-1]
    for c in cmds:
        assert c[:5] == ["codesign", "--force", "--sign", "-", "--timestamp=none"][:5]
        assert "--deep" not in c
    assert len(cmds) == 5


def test_verify_command_is_strict_deep():
    cmd = sm.verify_commands(Path("X.app"))[0]
    assert cmd[:2] == ["codesign", "--verify"]
    assert {"--deep", "--strict", "--verbose=2"} <= set(cmd)


def test_dmg_has_applications_link_and_udzo(tmp_path):
    cmds = sm.dmg_commands(Path("a/OctaPro.app"), Path("o.dmg"), tmp_path / "s")
    assert cmds[0][0] == "ditto"
    assert cmds[1][:3] == ["ln", "-s", "/Applications"]
    assert "UDZO" in cmds[2] and cmds[2][0] == "hdiutil"


def test_dry_run_main(tmp_path, capsys):
    app = make_app(tmp_path)
    rc = sm.main(["--app", str(app), "--dmg", str(tmp_path / "o" / "x.dmg"),
                  "--stage", str(tmp_path / "stage"), "--dry-run"])
    assert rc == 0
    out = capsys.readouterr().out
    assert out.count("+ codesign") == 6  # 4 Mach-O + bundle + verify
    assert "hdiutil create" in out


def test_rejects_non_bundle_and_existing_stage(tmp_path, capsys):
    assert sm.main(["--app", str(tmp_path), "--dry-run"]) == 2
    app = make_app(tmp_path)
    (tmp_path / "stage").mkdir()
    assert sm.main(["--app", str(app), "--dmg", str(tmp_path / "x.dmg"),
                    "--stage", str(tmp_path / "stage"), "--dry-run"]) == 2
    assert "already exists" in capsys.readouterr().err


def test_dmg_requires_stage(tmp_path):
    app = make_app(tmp_path)
    assert sm.main(["--app", str(app), "--dmg", str(tmp_path / "x.dmg"), "--dry-run"]) == 2


@pytest.mark.parametrize("data,expected", [(b"PK\x03\x04", False), (MACHO, True), (b"", False)])
def test_is_macho(tmp_path, data, expected):
    p = tmp_path / "f"
    p.write_bytes(data)
    assert sm.is_macho(p) is expected
