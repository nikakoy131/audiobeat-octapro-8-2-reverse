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
        "ubuntu-22.04", "macos-latest", "windows-latest"]


def test_default_permissions_read_only_publish_job_writes():
    t = text()
    assert re.search(r"^permissions:\s*\n\s+contents:\s*read\s*$", t, re.M)
    pub = t[t.index("  publish:"):]
    assert "contents: write" in pub
    assert "startsWith(github.ref, 'refs/tags/app-v')" in pub


def test_prerelease_for_suffixed_tags_and_all_installer_kinds():
    t = text()
    assert "prerelease: ${{ contains(github.ref_name, '-') }}" in t
    for kind in ("AppImage", "deb", "rpm", "dmg", "msi", "nsis"):
        assert kind in t, kind
    assert "SHA256SUMS" in t


def test_no_signing_secrets_and_cli_release_untouched():
    t = text().lower()
    for word in ("secrets.", "codesign", "signtool", "notariz"):
        assert word not in t, word
    assert "app-v" not in (ROOT / ".github" / "workflows" / "release.yml").read_text()
