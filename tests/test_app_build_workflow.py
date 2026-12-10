"""Static checks of .github/workflows/app-build.yml (read as text; PyYAML is not a dependency)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WF = ROOT / ".github" / "workflows" / "app-build.yml"


def text() -> str:
    return WF.read_text(encoding="utf-8")


def test_matrix_is_exactly_the_three_runners():
    m = re.search(r"^\s*os:\s*\[([^\]]*)\]", text(), re.M)
    assert m, "no os matrix"
    assert [s.strip() for s in m.group(1).split(",")] == [
        "ubuntu-22.04", "macos-latest", "windows-latest"]


def test_builds_engine_prototype_a_and_b():
    t = text()
    assert "app/engine/octapro-engine.spec" in t
    assert "pyinstaller" in t
    assert re.search(r"npm run tauri build", t)
    assert "cargo build --release -p proto-slint" in t


def test_build_only_no_tests_scenarios_or_signing():
    t = text().lower()
    for word in ("pytest", "cargo test", "npm test", "vitest", "run-scenario", "run-all",
                 "scenario", "codesign", "signtool", "notariz", "signing", "secrets."):
        assert word not in t, word


def test_artefacts_uploaded_per_os():
    t = text()
    uploads = re.findall(r"actions/upload-artifact@", t)
    assert len(uploads) >= 3
    assert "matrix.os" in t
    for name in ("engine", "prototype-a", "prototype-b"):
        assert re.search(rf"name:\s*{name}-\$\{{\{{ matrix\.os \}}\}}", t), name


def test_triggers_and_permissions():
    t = text()
    for path in ("app/**", "src/**", "pyproject.toml", ".github/workflows/app-build.yml"):
        assert f"- '{path}'" in t or f'- "{path}"' in t or f"- {path}" in t, path
    assert re.search(r"^permissions:\s*\n\s+contents:\s*read\s*$", t, re.M)


def test_linux_system_packages_only_on_ubuntu():
    t = text()
    i = t.index("libwebkit2gtk-4.1-dev")
    window = t[max(0, i - 400): i]
    assert "runner.os == 'Linux'" in window


def test_existing_ci_workflow_untouched_by_name():
    assert (ROOT / ".github" / "workflows" / "ci.yml").exists()
