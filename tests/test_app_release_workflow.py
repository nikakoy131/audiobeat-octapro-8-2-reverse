"""Static checks of .github/workflows/app-release.yml (read as text; PyYAML is not a dependency)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WF = ROOT / ".github" / "workflows" / "app-release.yml"


def text() -> str:
    return WF.read_text(encoding="utf-8")


def test_triggers_on_app_tags_only_and_manual_dry_build():
    t = text()
    assert re.search(r"tags:\s*\n\s+- 'app-v\*'", t)
    assert "workflow_dispatch" in t
    assert "branches:" not in t


def test_matrix_is_the_three_runners():
    m = re.search(r"^\s*os:\s*\[([^\]]*)\]", text(), re.M)
    assert m
    assert [s.strip() for s in m.group(1).split(",")] == [
        "ubuntu-26.04", "macos-latest", "windows-latest"]


def test_default_permissions_read_only_publish_job_writes():
    t = text()
    assert re.search(r"^permissions:\s*\n\s+contents:\s*read\s*$", t, re.M)
    pub = t[t.index("  publish:"):]
    assert "contents: write" in pub
    assert "startsWith(github.ref, 'refs/tags/app-v')" in pub


def build_section() -> str:
    t = text()
    return t[: t.index("  publish:")]


def test_prerelease_for_suffixed_tags_and_checksums():
    t = text()
    assert "prerelease: ${{ contains(github.ref_name, '-') }}" in t
    assert "SHA256SUMS" in t
    assert "contents: write" in t[t.index("  publish:"):]


def test_no_msi_nsis_and_no_inline_rename_loop():
    t = text().lower()
    assert "msi" not in re.findall(r"[a-z]+", t)
    assert "nsis" not in t
    assert "for f in" not in t
    assert "basename" not in t


def test_windows_portable_build_only_in_windows_step():
    b = build_section()
    assert b.count("--no-bundle") == 1
    assert b.count("--features embedded-engine") == 1
    i = b.index("--no-bundle")
    step_start = b.rfind("      - name:", 0, i)
    assert "runner.os == 'Windows'" in b[step_start:i]
    assert "pack_engine.py" in b
    j = b.index("pack_engine.py")
    assert "runner.os == 'Windows'" in b[b.rfind("      - name:", 0, j):j]
    assert "OCTAPRO_ENGINE_ZIP" in b


def test_collector_called_with_tag_on_tag_runs():
    b = build_section()
    assert "app/ci/collect_release.py" in b
    assert "--tag" in b
    assert "--build-dir app/target/release" in b
    assert "RUNNER_OS" in b and "RUNNER_ARCH" in b


def test_self_test_steps():
    b = build_section()
    assert "--engine-selftest" in b
    win = b[b.index("Start-Process"):]
    for word in ("OCTAPRO_ENGINE_CACHE", "WaitForExit", "ConvertFrom-Json", "extracted",
                 "-PassThru"):
        assert word in b, word
    assert win
    assert b.count("--engine-selftest") >= 2
    assert re.search(r"OCTAPRO_ENGINE=", b)


def test_upload_name_and_release_notes_limits():
    t = text()
    assert "name: installers-${{ matrix.os }}" in t
    body = t[t.index("body: |"):]
    for word in ("WebView2", "SmartScreen", "glibc", "26.04", "HID"):
        assert word in body, word


def test_no_signing_secrets_and_cli_release_untouched():
    t = text().lower()
    for word in ("secrets.", "codesign", "signtool", "notariz"):
        assert word not in t, word
    assert "app-v" not in (ROOT / ".github" / "workflows" / "release.yml").read_text()


def test_freeze_step_installs_the_ble_extra_before_pyinstaller():
    t = (ROOT / ".github" / "workflows" / "app-release.yml").read_text(encoding="utf-8")
    assert "uv sync --group freeze --extra ble" in t
    assert t.index("uv sync --group freeze --extra ble") < t.index("uv run pyinstaller")
