"""Replay golden transcripts (`> ` = request line, `< ` = expected output line) against a real
`python -m octapro.engine` subprocess. Regenerate the `<` lines after an intended change with
`OCTAPRO_REGEN_GOLDEN=1 uv run pytest tests/test_engine_golden.py`, then review the diff."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

GOLDEN = Path(__file__).parent / "golden" / "engine"
FILES = sorted(GOLDEN.glob("*.jsonl"))


def normalise(line: str) -> str:
    obj = json.loads(line)
    res = obj.get("result")
    if isinstance(res, dict) and "engine_version" in res:
        res["engine_version"] = "<ver>"
        res["platform"] = "<platform>"  # linux / darwin / win32 depending on the runner
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


TMP = "<TMP>"  # placeholder for a per-test temporary folder in golden files that touch files


def run_engine(requests: list[str]) -> list[str]:
    proc = subprocess.run(
        [sys.executable, "-m", "octapro.engine"],
        input="".join(r + "\n" for r in requests),
        capture_output=True, text=True, timeout=30, check=True,
    )
    return [normalise(x) for x in proc.stdout.splitlines()]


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
    actual = [a.replace(folder, TMP) for a in run_engine([r.replace(TMP, folder) for r in reqs])]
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
