"""Offline tests for the dialog-scenario expectations (app/vm/expected_values.py helpers)."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import expected_values as ev  # noqa: E402

SCENARIOS = ROOT / "app" / "vm" / "scenarios"


def _items(expect: dict) -> list[dict]:
    dv = expect.get("dump_values", [])
    return [dv] if isinstance(dv, dict) else dv


def test_seed_values_without_packets():
    v = ev.dialog_values({}, ["gain_box_1", "ps_active", "ng_field", "rt_cell_1_1"])
    assert v["gain_box_1"] == "-7.0"
    assert v["ng_field"] == "-88.0"
    assert v["ps_active"] in ("M1", "M2", "M3", "M4", "M5", "M6", "")
    assert v["rt_cell_1_1"].isdigit()


def test_routing_packets_change_the_cell():
    spec = {"builder_packets": [
        {"helper": "routing_rmw", "args": [3, {"HL-3": 40}]},
        {"helper": "routing_rmw", "args": [2, {"BT-R": 0}]},
    ]}
    v = ev.dialog_values(spec, ["rt_cell_3_3", "rt_cell_2_8"])
    # seed low source is "Opt" (-> LL bank) so IN-3 is LL-3; HL-3 is not what the cell shows
    assert v["rt_cell_2_8"] == "0"
    assert v["rt_cell_3_3"] != "40"
    spec["builder_packets"].insert(0, {"builder": "build_source_low", "args": [0]})
    v = ev.dialog_values(spec, ["rt_cell_3_3"])
    assert v["rt_cell_3_3"] == "40"


def test_preset_save_recall_and_gain():
    spec = {"builder_packets": [
        {"builder": "build_preset_save", "args": [3]},
        {"builder": "build_channel_gain", "args": [1, -20.0]},
        {"helper": "preset_recall_seq", "args": [3]},
    ]}
    v = ev.dialog_values(spec, ["ps_active", "gain_box_1"])
    assert v == {"ps_active": "M3", "gain_box_1": "-7.0"}


def test_noise_gate_field():
    spec = {"builder_packets": [{"builder": "build_noise_gate_set", "args": [-80.0]}]}
    assert ev.dialog_values(spec, ["ng_field"]) == {"ng_field": "-80.0"}


def test_unknown_id_is_not_derivable():
    assert ev.dialog_values({}, ["fw_text"]) == {}


FILES = sorted(SCENARIOS.glob("dialog-*.expect.json"))


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_scenario_expectations_match_derived_values(path):
    expect = json.loads(path.read_text())
    if any(b.get("helper") == "dat_import" for b in expect.get("builder_packets", [])):
        pytest.skip("needs the exported file of a run (checked by check_packets.py)")
    for item in _items(expect):
        spec = dict(expect)
        if "upto" in item:  # the dump was taken after the first n expected packet groups
            spec["builder_packets"] = expect["builder_packets"][: item["upto"]]
        derived = ev.dialog_values(spec, list(item["values"]))
        for k, want in item["values"].items():
            # session-only and emulator-text ids are not part of the amp model (fixed by the UI)
            assert k in derived or k.startswith(("link_", "br_", "sens_", "fw_", "sw_")), (
                f"{path.name}: {k} not derivable")
            if k in derived:
                assert derived[k] == want, f"{path.name}: {k}"
