"""app/ci/pack_engine.py: deterministic engine zip (offline)."""

import importlib.util
import os
import stat
import zipfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "app" / "ci" / "pack_engine.py"
spec = importlib.util.spec_from_file_location("pack_engine", SCRIPT)
assert spec and spec.loader
pe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pe)


def make_tree(root: Path) -> None:
    (root / "_internal" / "sub").mkdir(parents=True)
    exe = root / "octapro-engine"
    exe.write_bytes(b"#!engine")
    exe.chmod(0o755)
    (root / "_internal" / "lib.so").write_bytes(b"lib")
    (root / "_internal" / "sub" / "data.txt").write_text("x")


def test_deterministic(tmp_path):
    src = tmp_path / "src"
    make_tree(src)
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    pe.pack(src, a)
    os.utime(src / "_internal" / "lib.so", (1, 1))  # mtime must not matter
    pe.pack(src, b)
    assert a.read_bytes() == b.read_bytes()


def test_entries_relative_and_exec_bit(tmp_path):
    src = tmp_path / "src"
    make_tree(src)
    z = tmp_path / "e.zip"
    pe.pack(src, z)
    with zipfile.ZipFile(z) as zf:
        names = zf.namelist()
        assert names == sorted(names)
        assert "octapro-engine" in names and "_internal/sub/data.txt" in names
        assert all(not n.startswith("/") and "\\" not in n for n in names)
        mode = zf.getinfo("octapro-engine").external_attr >> 16
        assert mode & stat.S_IXUSR
        assert not zf.getinfo("_internal/lib.so").external_attr >> 16 & stat.S_IXUSR


def test_refuses_empty_and_missing_exe(tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError):
        pe.pack(tmp_path / "empty", tmp_path / "z.zip")
    (tmp_path / "noexe").mkdir()
    (tmp_path / "noexe" / "x").write_text("1")
    with pytest.raises(ValueError):
        pe.pack(tmp_path / "noexe", tmp_path / "z.zip")


def test_windows_exe_name_accepted(tmp_path):
    src = tmp_path / "w"
    src.mkdir()
    (src / "octapro-engine.exe").write_bytes(b"MZ")
    pe.pack(src, tmp_path / "w.zip")


def test_main_exit_codes(tmp_path):
    assert pe.main([str(tmp_path / "nope"), str(tmp_path / "z.zip")]) == 2
