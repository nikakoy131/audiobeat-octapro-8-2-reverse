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
        "ubuntu-26.04", "macos-latest", "windows-latest"]


def test_builds_engine_and_tauri_app_without_slint():
    t = text()
    assert "app/engine/octapro-engine.spec" in t
    assert "pyinstaller" in t
    assert re.search(r"npm run tauri build", t)  # Linux/macOS bundles; Windows adds --no-bundle
    assert "slint" not in t.lower()


def test_build_only_no_tests_scenarios_or_developer_signing():
    t = text().lower()
    for word in ("pytest", "cargo test", "npm test", "vitest", "run-scenario", "run-all",
                 "scenario", "signtool", "notariz", "apple_certificate", "secrets."):
        assert word not in t, word


def test_artefacts_uploaded_per_os():
    t = text()
    uploads = re.findall(r"actions/upload-artifact@", t)
    assert len(uploads) >= 2
    assert "matrix.os" in t
    for name in ("engine", "app"):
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


def step_names(path: Path) -> list[str]:
    t = path.read_text(encoding="utf-8")
    t = t[: t.index("  publish:")] if "  publish:" in t else t
    return re.findall(r"^      - name: (.+)$", t, re.M)


def test_build_steps_match_the_release_workflow():
    rel = step_names(ROOT / ".github" / "workflows" / "app-release.yml")
    bld = step_names(WF)
    only_release = {"Engine version from the tag"}
    only_build = {"Upload the frozen engine"}
    assert [s for s in rel if s not in only_release] == [s for s in bld if s not in only_build]
    assert only_release <= set(rel) and only_build <= set(bld)


def test_self_test_and_collector_present_without_tag():
    t = text()
    assert "--engine-selftest" in t
    assert "app/ci/collect_release.py" in t
    assert "--tag" not in t
    assert "--no-bundle" in t and "--features embedded-engine" in t
    assert "pack_engine.py" in t


def test_selftest_word_is_not_a_test_suite():
    assert "selftest" in text()


def test_uploads_engine_and_app_artefacts():
    t = text()
    assert "name: engine-${{ matrix.os }}" in t
    assert "name: app-${{ matrix.os }}" in t
    assert "path: release-files/*" in t


def test_existing_ci_workflow_untouched_by_name():
    assert (ROOT / ".github" / "workflows" / "ci.yml").exists()


def test_freeze_step_installs_the_ble_extra_before_pyinstaller():
    t = (ROOT / ".github" / "workflows" / "app-build.yml").read_text(encoding="utf-8")
    assert "uv sync --group freeze --extra ble" in t
    assert t.index("uv sync --group freeze --extra ble") < t.index("uv run pyinstaller")


def test_macos_signing_steps_identical_to_the_release_workflow():
    def block(path: Path) -> str:
        s = path.read_text(encoding="utf-8")
        a = s.index("      - name: Desktop app (macOS app bundle")
        return s[a: s.index("      - name: Desktop app (Windows portable exe")]

    assert block(WF) == block(ROOT / ".github" / "workflows" / "app-release.yml")
    assert "sign_macos.py" in block(WF)


def test_usb_backend_check_identical_in_both_workflows():
    def seg(path: Path) -> str:
        s = path.read_text(encoding="utf-8")
        a = s.index("      - name: Engine USB backend check")
        return s[a: s.index("      - name: Collect release files")]

    assert seg(WF) == seg(ROOT / ".github" / "workflows" / "app-release.yml")
