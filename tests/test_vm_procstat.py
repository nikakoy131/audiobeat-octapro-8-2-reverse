"""Offline tests for app/vm/procstat.py on a fake /proc tree."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import procstat  # noqa: E402


def _proc(root: Path, pid: int, ppid: int, name: str, utime: int, stime: int, rss_kb: int,
          cmdline: str | None = None):
    d = root / str(pid)
    d.mkdir(parents=True, exist_ok=True)
    # comm may contain spaces/parens: the parser must split after the last ')'
    (d / "stat").write_text(
        f"{pid} ({name}) S {ppid} 0 0 0 0 0 0 0 0 0 {utime} {stime} 0 0 20 0 1 0 1 0 0\n"
    )
    (d / "status").write_text(f"Name:\t{name}\nVmRSS:\t{rss_kb} kB\n")
    (d / "cmdline").write_bytes((cmdline or name).replace(" ", "\0").encode() + b"\0")


def test_descendants_and_sample(tmp_path):
    _proc(tmp_path, 100, 1, "shell", 10, 5, 1000)
    _proc(tmp_path, 101, 100, "web kit", 20, 0, 2000)
    _proc(tmp_path, 102, 101, "helper", 0, 4, 500)
    _proc(tmp_path, 200, 1, "other", 99, 99, 9999)
    pids = procstat.descendants(100, tmp_path)
    assert sorted(pids) == [100, 101, 102]
    ticks, rss = procstat.sample(pids, tmp_path)
    assert ticks == 10 + 5 + 20 + 4
    assert rss == 3500


def test_find_by_pattern(tmp_path):
    _proc(tmp_path, 300, 1, "octapro-engine", 0, 0, 10, cmdline="/x/octapro-engine --log-level x")
    _proc(tmp_path, 301, 1, "bash", 0, 0, 10)
    assert procstat.find_pids("octapro-engine", tmp_path) == [300]


def test_run_computes_cpu_and_rss(tmp_path):
    _proc(tmp_path, 100, 1, "app", 0, 0, 1000)
    state = {"t": 0.0}

    def clock():
        return state["t"]

    def sleep(dt):
        state["t"] += dt
        # 50 ticks per second of CPU at CLK_TCK=100 -> 50 % of one core
        t = int(state["t"] * 50)
        _proc(tmp_path, 100, 1, "app", t, 0, 1000 + int(state["t"] * 100))

    res = procstat.run(root_pid=100, seconds=2.0, hz=10, proc_root=tmp_path,
                       clk_tck=100, sleep=sleep, clock=clock)
    assert res["cpu_pct"] == pytest.approx(50.0, abs=1.0)
    assert res["rss_kb_max"] >= 1190
    assert res["samples"] >= 20
