#!/usr/bin/env python3
"""mksummary.py <dest> <run_id> <scenario> <rc> <target>: write ScenarioRun summary.json."""
import json
import sys
from pathlib import Path

dest, run_id, scenario, rc, target = sys.argv[1:6]
steps_file = Path(dest) / "steps.jsonl"
steps = [json.loads(line) for line in steps_file.read_text().splitlines()] if steps_file.exists() else []
ok = int(rc) == 0 and all(s["ok"] for s in steps)
summary = {"run_id": run_id, "scenario": scenario, "target": target or "none",
           "steps": steps, "result": "pass" if ok else "fail"}
(Path(dest) / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
