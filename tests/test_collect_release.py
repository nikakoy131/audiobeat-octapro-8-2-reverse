"""app/ci/collect_release.py: release file naming and sanity checks (offline)."""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "app" / "ci" / "collect_release.py"
spec = importlib.util.spec_from_file_location("collect_release", SCRIPT)
assert spec and spec.loader
cr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cr)


def touch(root: Path, rel: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(rel.encode())


def make_tree(root: Path, os_name: str) -> None:
    if os_name == "linux":
        touch(root, "bundle/appimage/OctaPro_0.1.1_amd64.AppImage")
        touch(root, "bundle/deb/OctaPro_0.1.1_amd64.deb")
        touch(root, "bundle/rpm/OctaPro-0.1.1-1.x86_64.rpm")
    elif os_name == "macos":
        touch(root, "bundle/dmg/OctaPro_0.1.1_aarch64.dmg")
        (root / "bundle/macos/OctaPro.app").mkdir(parents=True)
    else:
        touch(root, "octapro-tauri.exe")


@pytest.fixture
def conf(tmp_path: Path) -> Path:
    p = tmp_path / "tauri.conf.json"
    p.write_text(json.dumps({"version": "0.1.1"}))
    return p


def run(tmp_path: Path, conf: Path, os_name: str, arch: str, *extra: str) -> int:
    return cr.main([
        "--build-dir", str(tmp_path / "build"), "--os", os_name, "--arch", arch,
        "--out", str(tmp_path / "out"), "--conf", str(conf), *extra,
    ])


@pytest.mark.parametrize("os_name,arch,names", [
    ("linux", "x64", {"OctaPro_0.1.1_linux-x64.AppImage", "OctaPro_0.1.1_linux-x64.deb",
                      "OctaPro_0.1.1_linux-x64.rpm"}),
    ("macos", "arm64", {"OctaPro_0.1.1_macos-arm64.dmg"}),
    ("windows", "x64", {"OctaPro_0.1.1_windows-x64.exe"}),
])
def test_names_per_os(tmp_path, conf, os_name, arch, names):
    make_tree(tmp_path / "build", os_name)
    assert run(tmp_path, conf, os_name, arch) == 0
    got = {p.name for p in (tmp_path / "out").iterdir()}
    assert got == names
    for n in got:
        assert "amd64" not in n and "x86_64" not in n and "aarch64" not in n


def test_missing_expected_kind(tmp_path, conf):
    make_tree(tmp_path / "build", "linux")
    (tmp_path / "build/bundle/rpm/OctaPro-0.1.1-1.x86_64.rpm").unlink()
    assert run(tmp_path, conf, "linux", "x64") == 2


def test_duplicate_target(tmp_path, conf):
    make_tree(tmp_path / "build", "linux")
    touch(tmp_path / "build", "bundle/deb/other.deb")
    assert run(tmp_path, conf, "linux", "x64") == 2


@pytest.mark.parametrize("rel", ["bundle/msi/OctaPro_0.1.1_x64.msi",
                                 "bundle/nsis/OctaPro_0.1.1_x64-setup.exe"])
def test_forbidden_installers(tmp_path, conf, rel):
    make_tree(tmp_path / "build", "windows")
    touch(tmp_path / "build", rel)
    assert run(tmp_path, conf, "windows", "x64") == 2


def test_unknown_os_and_arch(tmp_path, conf):
    make_tree(tmp_path / "build", "windows")
    assert run(tmp_path, conf, "plan9", "x64") == 2
    assert run(tmp_path, conf, "windows", "mips") == 2


def test_tag_checks(tmp_path, conf):
    make_tree(tmp_path / "build", "windows")
    assert run(tmp_path, conf, "windows", "x64", "--tag", "app-v0.1.2-alpha.1") == 2
    assert run(tmp_path, conf, "windows", "x64", "--tag", "v0.1.1") == 2
    assert run(tmp_path, conf, "windows", "x64", "--tag", "app-v0.1.1-alpha.1") == 0


def test_tag_version():
    assert cr.tag_version("app-v0.1.1-alpha.1") == "0.1.1"
    assert cr.tag_version("app-v1.2.3") == "1.2.3"
    with pytest.raises(ValueError):
        cr.tag_version("app-v1.2")


def test_release_name():
    assert cr.release_name("exe", "0.1.1", "windows", "x64") == "OctaPro_0.1.1_windows-x64.exe"
