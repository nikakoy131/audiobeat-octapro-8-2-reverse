#!/usr/bin/env python3
"""Numbers from a prototype's OCTAPRO_METRICS_FILE lines and the shim log (stdlib only).

CLI (run in the guest by the metrics scenarios):
  metrics_calc.py summarise <run-dir> <target> <metrics-json-out>
"""
from __future__ import annotations

import json
import statistics
import sys
import time
from pathlib import Path

DAY_MS = 24 * 3600 * 1000


def median(values: list[float]) -> float:
    return float(statistics.median(values))


def read_lines(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip().startswith("{")]


def start_to_ready_ms(launch_ms: int, lines: list[dict]) -> int | None:
    ready = [ln["t_ms"] for ln in lines if ln.get("event") == "ready"]
    return ready[0] - launch_ms if ready else None


def fps(lines: list[dict]) -> float | None:
    frames = [ln for ln in lines if ln.get("event") == "frames"]
    total_ms = sum(f["window_ms"] for f in frames)
    if not frames or total_ms <= 0:
        return None
    return round(sum(f["count"] for f in frames) / total_ms * 1000, 1)


def epoch_to_ms_of_day(epoch_ms: int, utc_offset_s: int | None = None) -> int:
    off = (-time.timezone if utc_offset_s is None else utc_offset_s) * 1000
    return int((epoch_ms + off) % DAY_MS)


def release_to_packet_ms(
    releases_ms_of_day: list[int], packets_ms_of_day: list[int], window_ms: int = 250
) -> list[int]:
    """Delay from each release until the last EQ write around it reached the wire.

    Only packets within `window_ms` either side of the release count (the next drag's first
    write comes later than that). A write already sent before the release gives 0: the final
    value was on the wire when the button went up. Releases without any packet are dropped.
    """
    out = []
    for r in releases_ms_of_day:
        near = [p for p in packets_ms_of_day if r - window_ms <= p < r + window_ms]
        if near:
            out.append(max(0, max(near) - r))
    return out


def input_to_display_ms(inputs_ms: list[float], displays_ms: list[float]) -> list[float]:
    """Delay from each input to the first display update at or after it (same clock).

    Inputs after the last display update are dropped (nothing was shown for them yet).
    """
    shown = sorted(displays_ms)
    out: list[float] = []
    for t in inputs_ms:
        later = [d for d in shown if d >= t]
        if later:
            out.append(later[0] - t)
    return out


def eq_packet_times(shim_log: str, ch: int, band: int) -> list[int]:
    """ms-of-day of every EQ write for (ch, band) in a shim log (--ms-timestamps)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import packetcheck

    sub = 0x08 + band - 1
    times = []
    for e in packetcheck.parse_log(shim_log):
        if e["kind"] != "packet" or e["time_ms"] is None:
            continue
        p = e["pkt"]
        if p[2] == 0x0A and p[4] == 0xB7 and p[5] == ch and p[6] == sub:
            times.append(int(e["time_ms"]))
    return times


def summarise(run: Path, target: str, out: Path) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import metrics

    ready = []
    for f in sorted(run.glob("launch-*.jsonl")):
        launch = int((run / f"{f.stem}.t0").read_text())
        v = start_to_ready_ms(launch, read_lines(f))
        if v is not None:
            ready.append(v)
    if ready:
        metrics.append(out, target, "start_to_ready_ms", median(ready), "ms", 3000)
    idle = json.loads((run / "idle.json").read_text())
    drag = json.loads((run / "drag.json").read_text())
    metrics.append(out, target, "rss_idle_kib", idle["rss_kb_max"], "KiB")
    metrics.append(out, target, "cpu_idle_pct", idle["cpu_pct"], "% of one core", 3)
    metrics.append(out, target, "rss_drag_kib", drag["rss_kb_max"], "KiB")
    metrics.append(out, target, "cpu_drag_pct", drag["cpu_pct"], "% of one core")
    lines = read_lines(run / "drag.jsonl")
    f = fps(lines)
    if f is not None:
        metrics.append(out, target, "fps_drag", f, "fps", 30)
    rel = [epoch_to_ms_of_day(ln["t_ms"]) for ln in lines if ln.get("event") == "release"]
    log = (run / "shim.log").read_text(errors="replace") if (run / "shim.log").exists() else ""
    deltas = release_to_packet_ms(rel, eq_packet_times(log, 1, 12))
    if deltas:
        metrics.append(out, target, "release_to_packet_ms", median(deltas), "ms", 100)


def main(argv: list[str] | None = None) -> int:
    a = sys.argv[1:] if argv is None else argv
    if len(a) == 4 and a[0] == "summarise":
        summarise(Path(a[1]), a[2], Path(a[3]))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
