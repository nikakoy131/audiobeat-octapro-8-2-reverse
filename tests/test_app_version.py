"""All declarations of the desktop app version must agree (offline)."""

import json
import re
import tomllib
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
VERSION = "0.2.2"


def _lock_version(crate: str) -> str:
    data = tomllib.loads((APP / "Cargo.lock").read_text(encoding="utf-8"))
    return next(p["version"] for p in data["package"] if p["name"] == crate)


def test_tauri_conf_version():
    conf = json.loads((APP / "tauri/src-tauri/tauri.conf.json").read_text(encoding="utf-8"))
    assert conf["version"] == VERSION


def test_npm_versions():
    pkg = json.loads((APP / "tauri/package.json").read_text(encoding="utf-8"))
    lock = json.loads((APP / "tauri/package-lock.json").read_text(encoding="utf-8"))
    assert pkg["version"] == VERSION
    assert lock["version"] == VERSION
    assert lock["packages"][""]["version"] == VERSION


def test_cargo_versions():
    ws = tomllib.loads((APP / "Cargo.toml").read_text(encoding="utf-8"))
    assert ws["workspace"]["package"]["version"] == VERSION
    assert _lock_version("engine-client") == VERSION
    assert _lock_version("octapro-tauri") == VERSION


def test_version_is_semver():
    assert re.fullmatch(r"\d+\.\d+\.\d+", VERSION)
