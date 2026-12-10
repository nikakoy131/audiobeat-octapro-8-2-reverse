"""app/engine/smoke_client.py (stdlib-only) against `python -m octapro.engine` with `fake`."""

import json
import subprocess
import sys
from pathlib import Path

CLIENT = Path(__file__).parent.parent / "app" / "engine" / "smoke_client.py"
ENGINE = [sys.executable, "-m", "octapro.engine"]


def run(*args: str, engine: list[str] = ENGINE) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLIENT), *args, "--engine", *engine],
        capture_output=True, text=True, timeout=60,
    )


def test_default_script_one_line_per_step(tmp_path):
    out = tmp_path / "r.json"
    p = run("--transport", "fake", "--json-out", str(out))
    assert p.returncode == 0, p.stderr + p.stdout
    lines = [x for x in p.stdout.splitlines() if x.strip()]
    steps = ["hello", "connect", "channel.read", "eq.set_band", "channel.set_mute", "shutdown"]
    assert len(lines) == len(steps)
    for line, step in zip(lines, steps, strict=True):
        assert line.startswith("ok ") and step in line
    data = json.loads(out.read_text())
    assert [s["step"] for s in data["steps"]] == steps
    assert all(s["ok"] for s in data["steps"])


def test_metrics_script(tmp_path):
    p = run("--transport", "fake", "--script", "metrics")
    assert p.returncode == 0, p.stderr + p.stdout
    assert "hello" in p.stdout and "shutdown" in p.stdout


def test_failing_engine_exits_nonzero():
    p = run("--transport", "fake", engine=[sys.executable, "-c", "print('not json')"])
    assert p.returncode != 0
