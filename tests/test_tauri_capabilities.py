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


def _commands() -> dict[str, str]:
    """Name -> source text of every #[tauri::command] in main.rs."""
    main = (TAURI / "src-tauri" / "src" / "main.rs").read_text()
    out: dict[str, str] = {}
    pat = r"#\[tauri::command\]\s*((?:async )?fn (\w+).*?)(?=\n#\[tauri::command\]|\nfn |\n/// |\Z)"
    for m in re.finditer(pat, main, re.S):
        out[m.group(2)] = m.group(1)
    return out


def test_no_command_that_waits_for_the_engine_is_synchronous():
    """FR-016: a synchronous command that calls the engine would freeze the window."""
    cmds = _commands()
    assert {"engine_call", "write_flush", "write_resume", "write_drop_user"} <= set(cmds)
    for name, src in cmds.items():
        if "client(" in src:
            assert src.startswith("async fn"), f"{name} talks to the engine but is not async"
            assert "blocking(" in src, f"{name} must run on the blocking pool"


def test_every_ui_command_is_registered_in_the_handler():
    main = (TAURI / "src-tauri" / "src" / "main.rs").read_text()
    handler = main[main.index("generate_handler!"):]
    for name in _commands():
        assert name in handler, name
