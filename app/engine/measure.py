#!/usr/bin/env python3
"""Measure the engine (SC-002): size on disk, size as .tar.gz, median first-reply time of
`engine.hello` over N cold-ish runs, and resident memory after hello.

    measure.py --dir app/engine/dist/octapro-engine --out metrics/engine-linux.json \
               [--target engine-linux] [--runs 5] --engine CMD ...
"""

import argparse
import io
import json
import statistics
import subprocess
import sys
import tarfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vm"))
import metrics  # noqa: E402

HELLO = '{"jsonrpc":"2.0","id":1,"method":"engine.hello","params":{}}\n'


def size_disk_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in Path(path).rglob("*") if p.is_file())


def size_tgz_bytes(path: Path) -> int:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tf.add(str(path), arcname=Path(path).name)
    return len(buf.getvalue())


def median(values: list[float]) -> float:
    return float(statistics.median(values))


def _hello(cmd: list[str]) -> tuple[subprocess.Popen[str], float]:
    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True)
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write(HELLO)
    proc.stdin.flush()
    line = proc.stdout.readline()
    ms = (time.monotonic() - t0) * 1000
    if json.loads(line).get("result", {}).get("api_version") != 1:
        proc.kill()
        raise RuntimeError(f"unexpected hello reply: {line!r}")
    return proc, ms


def _stop(proc: subprocess.Popen[str]) -> None:
    assert proc.stdin is not None
    proc.stdin.close()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def first_reply_ms(cmd: list[str], runs: int = 5) -> float:
    times = []
    for _ in range(runs):
        proc, ms = _hello(cmd)
        times.append(ms)
        _stop(proc)
    return median(times)


def rss_kb(cmd: list[str]) -> int:
    """VmRSS of the engine process after hello, in KiB (Linux /proc)."""
    proc, _ = _hello(cmd)
    try:
        for line in Path(f"/proc/{proc.pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
        raise RuntimeError("VmRSS not found")
    finally:
        _stop(proc)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", type=Path, required=True, help="engine dist directory (sizes)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--target", default="engine-linux")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--engine", nargs=argparse.REMAINDER, required=True)
    a = ap.parse_args(argv)
    t, f = a.target, a.out
    metrics.append(f, t, "size_disk_bytes", size_disk_bytes(a.dir), "bytes", 40_000_000)
    metrics.append(f, t, "size_tgz_bytes", size_tgz_bytes(a.dir), "bytes")
    metrics.append(f, t, "first_reply_ms", round(first_reply_ms(a.engine, a.runs), 1), "ms", 1000)
    metrics.append(f, t, "rss_kb", rss_kb(a.engine), "KiB")
    for r in json.loads(f.read_text())[-4:]:
        print(f"{r['metric']}: {r['value']} {r['unit']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
