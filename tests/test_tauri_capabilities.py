"""The Tauri shell's capability file stays minimal: the system file dialog and nothing else new."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAURI = ROOT / "app" / "tauri"
CAP = TAURI / "src-tauri" / "capabilities" / "default.json"


def test_dialog_plugin_is_declared_in_cargo_and_npm():
    cargo = (TAURI / "src-tauri" / "Cargo.toml").read_text()
    assert re.search(r'^tauri-plugin-dialog\s*=\s*"2"', cargo, re.M)
    pkg = json.loads((TAURI / "package.json").read_text())
    assert pkg["dependencies"]["@tauri-apps/plugin-dialog"].startswith("^2")
    main = (TAURI / "src-tauri" / "src" / "main.rs").read_text()
    assert "tauri_plugin_dialog::init()" in main


def test_only_event_save_open_and_documents_folder_permissions():
    perms = set(json.loads(CAP.read_text())["permissions"])
    assert perms == {"core:event:allow-listen", "core:event:allow-unlisten",
                     "dialog:allow-save", "dialog:allow-open",
                     "core:path:allow-resolve-directory"}


def test_no_fs_or_shell_permission_anywhere():
    text = CAP.read_text() + (TAURI / "src-tauri" / "Cargo.toml").read_text()
    for word in ("fs:", "shell:", "plugin-fs", "plugin-shell", "http:"):
        assert word not in text, word
