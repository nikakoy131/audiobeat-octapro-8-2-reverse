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


def test_mixer_mode_dry_runs_every_new_method(tmp_path):
    out = tmp_path / "m.json"
    p = run("--transport", "fake", "--mixer", "--json-out", str(out))
    assert p.returncode == 0, p.stderr + p.stdout
    steps = [s["step"] for s in json.loads(out.read_text())["steps"]]
    for m in ("channel.read_all", "channel.set_delay", "channel.set_speaker_type", "channel.solo",
              "master.set_mute", "source.set_low", "source.set_high", "link.set",
              "delay.set_unit"):
        assert m in steps
    assert all(line.startswith("ok ") for line in p.stdout.splitlines() if line.strip())


def test_mixer_mode_fails_on_an_engine_without_the_methods(tmp_path):
    old = [sys.executable, "-c",
           "import sys,json\nfor l in sys.stdin:\n r=json.loads(l)\n print(json.dumps({"
           "'jsonrpc':'2.0','id':r['id'],'result':{'api_version':1,'engine_version':'x',"
           "'methods':[]}}),flush=True)"]
    p = run("--transport", "fake", "--mixer", engine=old)
    assert p.returncode != 0 and "FAIL hello" in p.stdout


def test_dialogs_script_every_new_method_dry_run(tmp_path):
    out = tmp_path / "r.json"
    p = run("--transport", "fake", "--dialogs", "--json-out", str(out))
    assert p.returncode == 0, p.stderr + p.stdout
    data = json.loads(out.read_text())
    steps = [s["step"] for s in data["steps"]]
    for m in ("routing.set", "bridge.set", "preset.save", "preset.recall", "preset.export",
              "preset.import", "sensitivity.set", "noise_gate.measure",
              "noise_gate.set_threshold", "noise_gate.set_enabled", "eq.reset"):
        assert m in steps, m
    assert all(s["ok"] for s in data["steps"])
