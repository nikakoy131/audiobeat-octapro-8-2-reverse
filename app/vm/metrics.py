#!/usr/bin/env python3
"""Append Measurement records (data-model.md) to a metrics JSON file (a JSON list).

CLI: metrics.py <file> <target> <metric> <value> <unit> [--target-value V]
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import sys
from pathlib import Path


def environment() -> dict:
    return {
        "host_cpus": os.cpu_count(),
        "os": platform.system(),
        "display": "Xvfb 1600x1000x24",
        "renderer": os.environ.get("OCTAPRO_RENDERER", "software"),
    }


def append(path: Path, target: str, metric: str, value: float, unit: str,
           target_value: float | None = None, env: dict | None = None) -> dict:
    rec: dict = {"target": target, "metric": metric, "value": value, "unit": unit,
                 "environment": env or environment(),
                 "date": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")}
    if target_value is not None:
        rec["target_value"] = target_value
    records = json.loads(path.read_text()) if path.exists() else []
    records.append(rec)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, indent=2) + "\n")
    return rec


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("file", type=Path)
    ap.add_argument("target")
    ap.add_argument("metric")
    ap.add_argument("value", type=float)
    ap.add_argument("unit")
    ap.add_argument("--target-value", type=float)
    a = ap.parse_args(argv)
    append(a.file, a.target, a.metric, a.value, a.unit, a.target_value)
    return 0


if __name__ == "__main__":
    sys.exit(main())
