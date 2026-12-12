#!/usr/bin/env python3
"""CPU % and RSS of a process tree from /proc, sampled at 10 Hz for N seconds -> JSON.

CLI: procstat.py (--pid PID | --name PATTERN) [--seconds 10] [--hz 10]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path


def _read(p: Path) -> str:
    try:
        return p.read_text(errors="replace")
    except OSError:
        return ""


def _pids(root: Path) -> list[int]:
    return [int(p.name) for p in root.iterdir() if p.name.isdigit()] if root.is_dir() else []


def _ppid(pid: int, root: Path) -> int | None:
    s = _read(root / str(pid) / "stat")
    if ")" not in s:
        return None
    return int(s.rsplit(")", 1)[1].split()[1])


def descendants(pid: int, root: Path = Path("/proc")) -> list[int]:
    kids: dict[int, list[int]] = {}
    for p in _pids(root):
        pp = _ppid(p, root)
        if pp is not None:
            kids.setdefault(pp, []).append(p)
    out, todo = [], [pid]
    while todo:
        cur = todo.pop()
        if (root / str(cur)).is_dir():
            out.append(cur)
        todo += kids.get(cur, [])
    return out


def find_pids(pattern: str, root: Path = Path("/proc")) -> list[int]:
    me = os.getpid()
    hits = []
    for p in _pids(root):
        if p == me:
            continue
        cmd = _read(root / str(p) / "cmdline").replace("\0", " ")
        if pattern in cmd:
            hits.append(p)
    return sorted(hits)


def sample(pids: list[int], root: Path = Path("/proc")) -> tuple[int, int]:
    """(cumulative cpu ticks utime+stime, RSS in kB) summed over pids."""
    ticks = rss = 0
    for p in pids:
        s = _read(root / str(p) / "stat")
        if ")" in s:
            f = s.rsplit(")", 1)[1].split()
            ticks += int(f[11]) + int(f[12])
        for line in _read(root / str(p) / "status").splitlines():
            if line.startswith("VmRSS:"):
                rss += int(line.split()[1])
    return ticks, rss


def run(
    root_pid: int | None = None,
    name: str | None = None,
    seconds: float = 10.0,
    hz: float = 10.0,
    proc_root: Path = Path("/proc"),
    clk_tck: int | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> dict:
    tck = clk_tck or os.sysconf("SC_CLK_TCK")
    t0 = clock()
    base_ticks: int | None = None
    last_ticks = 0
    rss_max = rss_sum = n = 0
    t_last = t0

    def tree() -> list[int]:
        if root_pid is not None:
            return descendants(root_pid, proc_root)
        roots = find_pids(name or "", proc_root)
        return sorted({d for r in roots for d in descendants(r, proc_root)})

    while True:
        ticks, rss = sample(tree(), proc_root)
        now = clock()
        if base_ticks is None:
            base_ticks, t_first = ticks, now
        last_ticks, t_last = ticks, now
        rss_max, rss_sum, n = max(rss_max, rss), rss_sum + rss, n + 1
        if now - t0 >= seconds:
            break
        sleep(1.0 / hz)
    dt = max(t_last - t_first, 1e-9)
    cpu = max(last_ticks - base_ticks, 0) / tck / dt * 100.0
    return {"samples": n, "seconds": round(dt, 3), "cpu_pct": round(cpu, 2),
            "rss_kb_max": rss_max, "rss_kb_avg": rss_sum // max(n, 1)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--pid", type=int)
    g.add_argument("--name")
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--hz", type=float, default=10.0)
    a = ap.parse_args(argv)
    print(json.dumps(run(a.pid, a.name, a.seconds, a.hz)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
