#!/usr/bin/env python3
"""Load, validate and render the scripted walk through the original app's screens.

walk.json: {"steps": [{"name", "actions": [[xdotool args...], ...], "cancel": [[...]],
"state_changing": bool}]}. Coordinates are plain numbers; nothing from vendor files.

CLI: walk.py render <walk.json> <act.sh path>   -> shell commands, one per line
     walk.py validate <walk.json>
"""
from __future__ import annotations

import json
import re
import shlex
import sys
from dataclasses import dataclass, field
from pathlib import Path

_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_CONFIRM_KEYS = {"Return", "KP_Enter", "KP_Return"}


class WalkError(ValueError):
    pass


@dataclass
class Step:
    name: str
    actions: list[list[str]]
    cancel: list[list[str]] = field(default_factory=list)
    state_changing: bool = False
    wait: float | None = None


def load(path: Path) -> list[Step]:
    raw = json.loads(Path(path).read_text())
    steps: list[Step] = []
    seen: set[str] = set()
    for i, s in enumerate(raw["steps"], 1):
        name = s["name"]
        if not _NAME.match(name):
            raise WalkError(f"step {i}: bad name {name!r} (use a-z, 0-9, '-')")
        if name in seen:
            raise WalkError(f"duplicate step name {name!r}")
        seen.add(name)
        step = Step(name, [[str(a) for a in act] for act in s.get("actions", [])],
                    [[str(a) for a in act] for act in s.get("cancel", [])],
                    bool(s.get("state_changing", False)), s.get("wait"))
        if step.state_changing:
            if not step.cancel:
                raise WalkError(f"{name}: state_changing step needs cancel actions")
            if "confirm" in s or any(a in _CONFIRM_KEYS for act in step.actions for a in act):
                raise WalkError(f"{name}: state_changing step must not confirm")
        steps.append(step)
    return steps


def output_names(steps: list[Step]) -> list[str]:
    return [f"{i:02d}-{s.name}.png" for i, s in enumerate(steps, 1)]


def render(steps: list[Step], act: str) -> list[str]:
    cmds: list[str] = []
    for s in steps:
        n = len(s.actions)
        for j, action in enumerate(s.actions or [[]], 1):
            last = j == n or n == 0
            label = s.name if last else f"{s.name} {j}/{n}"
            shot = shlex.quote(s.name) if last else "-"
            args = " ".join(shlex.quote(a) for a in action)
            prefix = f"WAIT={s.wait} " if s.wait is not None else ""
            cmds.append(f"{prefix}{act} {shlex.quote(label)} {shot} -- {args}".rstrip())
        for action in s.cancel:
            args = " ".join(shlex.quote(a) for a in action)
            cmds.append(f"{act} {shlex.quote(s.name + ' cancel')} - -- {args}")
    return cmds


def main(argv: list[str] | None = None) -> int:
    a = sys.argv[1:] if argv is None else argv
    if len(a) >= 2 and a[0] in ("render", "validate"):
        steps = load(Path(a[1]))
        if a[0] == "render":
            print("\n".join(render(steps, a[2] if len(a) > 2 else "act.sh")))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
