"""Feature 007 VM scenarios: expect files, scenario scripts and run-all wiring (offline)."""

import json
import re
import subprocess
from pathlib import Path

import pytest

from octapro.engine.linkhealth import CAUSES  # noqa: F401  (documented causes)
from octapro.transport.linksim import LinkProfile

ROOT = Path(__file__).resolve().parents[1]
SC = ROOT / "app" / "vm" / "scenarios"
NAMES = ["link-good", "link-slow-drag", "link-stall-recover", "link-drop-replay",
         "link-drop-repeat", "dialog-connection", "dialog-connection-noadapter"]
KNOWN_KEYS = {
    "source", "session_opens", "reads_after_open", "replayed", "max_writes", "read_blocks",
    "no_writes", "absent_addr", "builder_packets", "count_cmd", "dump_regex",
}


@pytest.mark.parametrize("name", NAMES)
def test_scenario_script_and_expect_file_are_valid(name):
    script = SC / f"{name}.sh"
    assert script.is_file() and script.stat().st_mode & 0o100, "executable like the others"
    assert subprocess.run(["bash", "-n", str(script)]).returncode == 0
    text = script.read_text()
    assert "# requires: app/target/release/octapro-tauri" in text and "# target: shell" in text
    assert "mixer-common.sh" in text and "close_app" in text
    expect = json.loads((SC / f"{name}.expect.json").read_text())
    assert set(expect) <= KNOWN_KEYS, set(expect) - KNOWN_KEYS
    for it in expect.get("dump_regex", []):
        re.compile(it["pattern"])
        assert f"snap_dump {it['dump'].removeprefix('dump-').removesuffix('.json')}" in text, it


@pytest.mark.parametrize("name", NAMES)
def test_link_profile_in_the_script_parses(name):
    text = (SC / f"{name}.sh").read_text()
    for m in re.finditer(r'OCTAPRO_LINK_SIM="([^"]*)"', text):
        prof = m.group(1).replace("$CONNECT_MS", "3000").replace("$DROP_AT", "40")
        LinkProfile.parse(prof)


def test_ble_sim_scenarios_read_packets_from_the_engine_link_log():
    for name in ("link-good", "link-drop-replay", "link-drop-repeat"):
        assert "OCTAPRO_TRANSPORT=ble-sim" in (SC / f"{name}.sh").read_text()
        assert json.loads((SC / f"{name}.expect.json").read_text())["source"] == "engine-link-log"


def test_the_repeat_scenario_covers_the_new_requirements():
    text = (SC / "link-drop-repeat.sh").read_text()
    assert "disconnect_every=" in text and "reconnecting" in text and "conn_stats" in text
    e = json.loads((SC / "link-drop-repeat.expect.json").read_text())
    assert e["session_opens"]["min"] >= 4 and "reads_after_open" in e
    assert e["max_writes"][0]["last_db"]


def test_run_all_lists_every_new_scenario_after_the_old_ones():
    text = (ROOT / "app" / "vm" / "run-all.sh").read_text()
    order = [text.index(n) for n in ["dialogs-fidelity", *NAMES]]
    assert order == sorted(order)


def test_common_helpers_exist():
    text = (SC / "mixer-common.sh").read_text()
    for fn in ("wait_link", "link_level_is", "wait_loaded", "wait_pending", "dump_value"):
        assert re.search(rf"^{fn}\(\)", text, re.M), fn
    assert "OCTAPRO_LINK_SIM" in text and "OCTAPRO_LINK_LOG" in text
