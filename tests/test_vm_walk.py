"""Offline tests for app/vm/walk.py (validation and rendering of the UI-reference walk)."""

import json
import shlex
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import walk  # noqa: E402


def _write(tmp_path, steps):
    p = tmp_path / "walk.json"
    p.write_text(json.dumps({"steps": steps}))
    return p


GOOD = [
    {"name": "connect", "actions": [["mousemove", "10", "10", "click", "1"]]},
    {
        "name": "open-factory-reset",
        "actions": [["mousemove", "20", "20", "click", "1"]],
        "state_changing": True,
        "cancel": [["key", "Escape"]],
    },
]


def test_load_valid(tmp_path):
    steps = walk.load(_write(tmp_path, GOOD))
    assert [s.name for s in steps] == ["connect", "open-factory-reset"]
    assert steps[1].state_changing and steps[1].cancel == [["key", "Escape"]]


def test_unique_names(tmp_path):
    with pytest.raises(walk.WalkError, match="duplicate"):
        walk.load(_write(tmp_path, [GOOD[0], GOOD[0]]))


def test_state_changing_needs_cancel(tmp_path):
    bad = [{"name": "x", "actions": [["key", "a"]], "state_changing": True}]
    with pytest.raises(walk.WalkError, match="cancel"):
        walk.load(_write(tmp_path, bad))


@pytest.mark.parametrize(
    "extra", [{"confirm": [["key", "Return"]]}, {"actions": [["key", "Return"]]}]
)
def test_state_changing_must_not_confirm(tmp_path, extra):
    step = {"name": "x", "actions": [["key", "a"]], "state_changing": True,
            "cancel": [["key", "Escape"]], **extra}
    with pytest.raises(walk.WalkError, match="confirm"):
        walk.load(_write(tmp_path, [step]))


def test_names_must_be_filename_safe(tmp_path):
    with pytest.raises(walk.WalkError, match="name"):
        walk.load(_write(tmp_path, [{"name": "Bad Name/..", "actions": []}]))


def test_output_names_and_render(tmp_path):
    steps = walk.load(_write(tmp_path, GOOD))
    assert walk.output_names(steps) == ["01-connect.png", "02-open-factory-reset.png"]
    cmds = walk.render(steps, act="/x/act.sh")
    # one screenshot per step, taken after the step's last action; cancel actions after it
    split = [shlex.split(c) for c in cmds]
    assert split[0] == ["/x/act.sh", "connect", "connect", "--", "mousemove", "10", "10",
                        "click", "1"]
    assert split[1][1:3] == ["open-factory-reset", "open-factory-reset"]
    assert split[2] == ["/x/act.sh", "open-factory-reset cancel", "-", "--", "key", "Escape"]


def test_multi_action_step_screenshots_last_only(tmp_path):
    step = {"name": "multi", "actions": [["key", "a"], ["key", "b"]]}
    cmds = walk.render(walk.load(_write(tmp_path, [step])), act="a.sh")
    assert [shlex.split(c) for c in cmds] == [
        ["a.sh", "multi 1/2", "-", "--", "key", "a"],
        ["a.sh", "multi", "multi", "--", "key", "b"],
    ]


def test_shipped_walk_is_valid():
    p = ROOT / "app" / "vm" / "ref" / "walk.json"
    if p.exists():
        walk.load(p)


def test_wait_prefix(tmp_path):
    step = {"name": "slow", "actions": [["key", "a"]], "wait": 12}
    cmds = walk.render(walk.load(_write(tmp_path, [step])), act="a.sh")
    assert shlex.split(cmds[0])[0] == "WAIT=12"
