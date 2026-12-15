"""Every scenario listed in app/vm/run-all.sh has its script and, for the feature 009 ones, its
expectation file; every expectation names only dump sections the app writes."""
from __future__ import annotations

import json
import re
from pathlib import Path

VM = Path(__file__).resolve().parents[1] / "app" / "vm"
SECTIONS = {"values", "states", "items", "titles", "classes", "hidden"}


def _listed() -> list[str]:
    text = (VM / "run-all.sh").read_text()
    block = text[text.index("scenarios=(") : text.index(")\nfail=0")]
    return re.findall(r"[a-z][a-z0-9-]+", block.replace("scenarios=(", ""))


def test_every_listed_scenario_has_a_script():
    names = _listed()
    assert "conn-connect-from-combo" in names and "harness-selftest" in names
    for n in names:
        assert (VM / "scenarios" / f"{n}.sh").is_file(), n


def test_connection_scenarios_have_expectations_with_known_sections():
    names = [n for n in _listed() if n.startswith("conn-") or n.startswith("dialog-connection")]
    assert len([n for n in names if n.startswith("conn-")]) == 8
    for n in names:
        path = VM / "scenarios" / f"{n}.expect.json"
        assert path.is_file(), n
        for item in json.loads(path.read_text()).get("dump_regex", []):
            assert item.get("section", "values") in SECTIONS, (n, item)
            re.compile(item["pattern"])
