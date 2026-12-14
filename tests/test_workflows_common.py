"""Static checks shared by all workflows (read as text; PyYAML is not a dependency)."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WF_DIR = ROOT / ".github" / "workflows"
WORKFLOWS = sorted(WF_DIR.glob("*.yml"))


def read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def test_four_workflows_exist():
    assert {p.name for p in WORKFLOWS} == {
        "ci.yml", "app-build.yml", "app-release.yml", "release.yml"}


def test_no_literal_python_version_or_matrix_in_workflows():
    for p in WORKFLOWS:
        t = read(p)
        assert "python-version" not in t, p.name
        assert not re.search(r"\b3\.1\d\b", t), p.name
        assert not re.search(r"uv python install[ \t]+\S", t), p.name


def test_every_uv_workflow_installs_python_bare():
    for p in WORKFLOWS:
        t = read(p)
        if re.search(r"\buv (sync|run|build)\b", t):
            assert re.search(r"run:\s*uv python install\s*$", t, re.M), p.name


def test_python_version_file_is_315():
    assert read(ROOT / ".python-version").strip() == "3.15"


def test_pyproject_python_settings():
    raw = read(ROOT / "pyproject.toml")
    data = tomllib.loads(raw)
    assert data["project"]["requires-python"] == ">=3.15"
    assert data["tool"]["mypy"]["python_version"] == "3.15"
    assert data["tool"]["ruff"]["target-version"] == "py313"
    line = next(ln for ln in raw.splitlines() if ln.startswith("target-version"))
    assert "#" in line and "VM guest" in line


ALLOWED_ACTIONS = {
    "actions/checkout": "v7",
    "actions/setup-node": "v7",
    "actions/upload-artifact": "v7",
    "actions/download-artifact": "v8",
    "astral-sh/setup-uv": "v10.4.2",
    "softprops/action-gh-release": "v3",
    "dtolnay/rust-toolchain": "stable",
}


def test_every_action_is_pinned_to_the_current_major():
    for p in WORKFLOWS:
        t = read(p)
        for name, ref in re.findall(r"uses:\s*([\w./-]+)@(\S+)", t):
            assert ALLOWED_ACTIONS.get(name) == ref, f"{p.name}: {name}@{ref}"
        assert "@v4" not in t and "@v2" not in t, p.name


def test_linux_runners_are_ubuntu_2604_only():
    for p in WORKFLOWS:
        t = read(p)
        assert "ubuntu-22.04" not in t and "ubuntu-latest" not in t, p.name
        assert re.search(r"ubuntu-\d", t), p.name
        for label in re.findall(r"ubuntu-[\w.]+", t):
            assert label == "ubuntu-26.04", f"{p.name}: {label}"


def test_node_26_wherever_setup_node_is_used():
    for p in WORKFLOWS:
        t = read(p)
        if "actions/setup-node" in t:
            versions = re.findall(r"node-version:\s*(\S+)", t)
            assert versions and set(versions) == {"26"}, p.name


def test_ci_and_app_build_triggers_are_deduplicated():
    for name in ("ci.yml", "app-build.yml"):
        t = read(WF_DIR / name)
        assert re.search(r"^  push:\s*\n    branches:\s*\[master\]", t, re.M), name
        assert "pull_request:" in t, name
        assert "workflow_dispatch" in t, name


def test_ci_has_no_hidapi_step():
    assert "hidapi" not in read(WF_DIR / "ci.yml")


def test_tauri_engines_floor_is_node_26():
    import json
    pkg = json.loads(read(ROOT / "app" / "tauri" / "package.json"))
    assert pkg["engines"] == {"node": ">=26"}
