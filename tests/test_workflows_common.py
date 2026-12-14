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
