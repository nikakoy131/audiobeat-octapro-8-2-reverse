"""Replay golden transcripts (`> ` = request line, `< ` = expected output line) against a real
`python -m octapro.engine` subprocess. Regenerate the `<` lines after an intended change with
`OCTAPRO_REGEN_GOLDEN=1 uv run pytest tests/test_engine_golden.py`, then review the diff."""

import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

GOLDEN = Path(__file__).parent / "golden" / "engine"
FILES = sorted(GOLDEN.glob("*.jsonl"))
KNOB_WAIT_S = 10.0  # generous: only reached when the heartbeat is slow


def normalise(line: str) -> str:
    obj = json.loads(line)
    res = obj.get("result")
    if isinstance(res, dict) and "engine_version" in res:
        res["engine_version"] = "<ver>"
        res["platform"] = "<platform>"  # linux / darwin / win32 depending on the runner
        res["ble"] = "<ble>"  # depends on whether bleak is installed on the runner
        res.pop("usb", None)  # additive (feature 008); depends on the libusb the runner has
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


TMP = "<TMP>"  # placeholder for a per-test temporary folder in golden files that touch files


def run_engine(requests: list[str], expect_knob: bool = False) -> list[str]:
    """Send one request at a time and wait for its reply (api 2 replies may come out of order,
    so a sequential client keeps the transcript deterministic). Asynchronous `event.knob` lines
    can land before or after the next reply; they are moved to the end of the transcript. After a
    `device.connect` reply, when the golden expects one, the first heartbeat's `event.knob` is
    awaited (up to KNOB_WAIT_S) so a slow runner cannot disconnect before the heartbeat has run."""
    proc = subprocess.Popen(
        [sys.executable, "-m", "octapro.engine"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    assert proc.stdin is not None and proc.stdout is not None
    out: queue.Queue[str | None] = queue.Queue()

    def pump() -> None:
        assert proc.stdout is not None
        for ln in proc.stdout:
            out.put(ln.rstrip("\n"))
        out.put(None)

    threading.Thread(target=pump, daemon=True).start()
    lines: list[str] = []
    eof = False

    def take(timeout: float) -> str | None:
        nonlocal eof
        try:
            item = out.get(timeout=timeout)
        except queue.Empty:
            return None
        if item is None:
            eof = True
        return item

    for r in requests:
        proc.stdin.write(r + "\n")
        proc.stdin.flush()
        while not eof:
            line = take(KNOB_WAIT_S)
            if line is None:
                break
            lines.append(line)
            if "id" in json.loads(line):
                break
        if expect_knob and '"method":"device.connect"' in r.replace(" ", ""):
            deadline = time.monotonic() + KNOB_WAIT_S
            while not eof and not any(json.loads(x).get("method") == "event.knob" for x in lines):
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                line = take(left)
                if line is not None:
                    lines.append(line)
    proc.stdin.close()
    proc.wait(timeout=30)
    while True:
        item = take(5)
        if item is None:
            break
        lines.append(item)
    # The fake amp's heartbeat repeats the same value, so how many `event.knob` lines arrive
    # depends on timing: keep each distinct one once.
    knob = list(dict.fromkeys(x for x in lines if json.loads(x).get("method") == "event.knob"))
    rest = [x for x in lines if json.loads(x).get("method") != "event.knob"]
    return [normalise(x) for x in rest + knob]


def split(path: Path) -> tuple[list[str], list[str]]:
    reqs, exp = [], []
    for line in path.read_text().splitlines():
        if line.startswith("> "):
            reqs.append(line[2:])
        elif line.startswith("< "):
            exp.append(line[2:])
    return reqs, exp


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_golden(path: Path, tmp_path: Path) -> None:
    reqs, expected = split(path)
    folder = tmp_path.as_posix()
    expect_knob = any('"method":"event.knob"' in e.replace(" ", "") for e in expected)
    actual = [a.replace(folder, TMP)
              for a in run_engine([r.replace(TMP, folder) for r in reqs], expect_knob)]
    if os.environ.get("OCTAPRO_REGEN_GOLDEN"):
        path.write_text("".join(f"> {r}\n" for r in reqs) + "".join(f"< {a}\n" for a in actual))
        return
    assert expected, "golden file has no expected lines; run with OCTAPRO_REGEN_GOLDEN=1"
    assert actual == [normalise(e) for e in expected]


def test_golden_files_present() -> None:
    assert {p.stem for p in FILES} == {
        "hello_connect_read", "eq_writes", "errors", "events",
        "mixer_writes", "mixer_solo", "mixer_errors", "mixer_read_all",
        "dialogs_writes", "dialogs_presets", "dialogs_files", "dialogs_errors"}
