"""Link health: round-trip classes, levels, adaptive timeouts, heartbeat interval and loss rules.

Pure state with explicit `now` (seconds) arguments, so tests need no clock and no threads.
Numbers and their rationale: specs/007-app-bluetooth/research.md R3 and R4.

Two RTT classes, because a block read is naturally 2-3x a short operation over BLE:
`op` (writes -- reply or GATT acknowledgement -- and short replies) and `block` (READ_BLOCK).
"""

import math
import re
import time
from collections import deque
from collections.abc import Callable
from typing import Any

from octapro.transport.ble_frame import expected_reply

OP = "op"
BLOCK = "block"
LEVELS = ("good", "slow", "very_slow")

EWMA_ALPHA = 0.3
WINDOW = 64
THRESHOLDS_MS: dict[str, tuple[float, float]] = {OP: (600.0, 2000.0), BLOCK: (1200.0, 4000.0)}
FALL_FACTOR = 0.8
FALL_SAMPLES = 3
STALL_MIN_MS = 5000.0
STALL_FACTOR = 2.0

TIMEOUT_FLOOR_S = 8.0
TIMEOUT_CEIL_S = 20.0
TIMEOUT_MIN_SAMPLES = 5

USB_HEARTBEAT_MIN_S = 0.45
USB_HEARTBEAT_MAX_S = 10.0
BLE_HEARTBEAT_MIN_S = 3.0
BLE_HEARTBEAT_MAX_S = 15.0

BLE_KINDS = ("ble", "ble-sim")
BLE_LOSS_FAILURES = 2
BLE_LOSS_SILENCE_S = 30.0
USB_LOSS_TIMEOUTS = 3
LOG_LINES = 300


def class_of_request(pkt: bytes) -> str:
    """READ_BLOCK is the block class; everything else (writes, short queries) is op."""
    e = expected_reply(pkt)
    return BLOCK if e.kind == "read" and e.dlen is not None else OP


def level_for(cls: str, ewma_ms: float) -> str:
    slow, very = THRESHOLDS_MS[cls]
    return "very_slow" if ewma_ms >= very else "slow" if ewma_ms >= slow else "good"


class ClassStats:
    """Last, EWMA (alpha 0.3), p95 and max over the last 64 samples of one RTT class."""

    def __init__(self) -> None:
        self.last_ms: float | None = None
        self.ewma_ms: float | None = None
        self.samples = 0
        self._window: deque[float] = deque(maxlen=WINDOW)

    def add(self, ms: float) -> None:
        self.last_ms = ms
        prev = self.ewma_ms
        self.ewma_ms = ms if prev is None else EWMA_ALPHA * ms + (1 - EWMA_ALPHA) * prev
        self._window.append(ms)
        self.samples += 1

    @property
    def p95_ms(self) -> float | None:
        if not self._window:
            return None
        ordered = sorted(self._window)
        return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]

    @property
    def max_ms(self) -> float | None:
        return max(self._window) if self._window else None

    def as_dict(self) -> dict[str, Any]:
        def r(v: float | None) -> float | None:
            return None if v is None else round(v, 1)

        return {
            "last_ms": r(self.last_ms),
            "ewma_ms": r(self.ewma_ms),
            "p95_ms": r(self.p95_ms),
            "max_ms": r(self.max_ms),
            "samples": self.samples,
        }


class _Tracker:
    """Level of one class with hysteresis: rises at once, falls after 3 low samples."""

    def __init__(self, cls: str) -> None:
        self.cls = cls
        self.level = 0
        self._below = 0

    def update(self, ewma_ms: float) -> None:
        raw = LEVELS.index(level_for(self.cls, ewma_ms))
        if raw >= self.level:
            self.level = raw
            self._below = 0
            return
        lower = THRESHOLDS_MS[self.cls][self.level - 1]
        if ewma_ms < FALL_FACTOR * lower:
            self._below += 1
            if self._below >= FALL_SAMPLES:
                self.level = raw
                self._below = 0
        else:
            self._below = 0


class LinkHealth:
    def __init__(self, kind: str, *, simulated: bool = False, now: float = 0.0) -> None:
        self.kind = kind
        self.simulated = simulated or kind == "ble-sim"
        self.op = ClassStats()
        self.block = ClassStats()
        self._trackers = {OP: _Tracker(OP), BLOCK: _Tracker(BLOCK)}
        self._last_class: str = OP
        self._in_flight: tuple[float, str] | None = None
        self._stalled_latch = False
        self.timeouts_total = 0
        self._failures = 0
        self._last_valid = now
        self.last_rtt_ms: float | None = None

    # -- recording ---------------------------------------------------------------------

    @property
    def is_ble(self) -> bool:
        return self.kind in BLE_KINDS

    def _stats(self, cls: str) -> ClassStats:
        return self.block if cls == BLOCK else self.op

    def begin(self, now: float, cls: str) -> None:
        self._in_flight = (now, cls)

    def end(self, now: float, ok: bool) -> None:
        if self._in_flight is None:
            return
        started, cls = self._in_flight
        self._in_flight = None
        ms = (now - started) * 1000.0
        if ok:
            stats = self._stats(cls)
            stats.add(ms)
            assert stats.ewma_ms is not None
            self._trackers[cls].update(stats.ewma_ms)
            self._last_class = cls
            self.last_rtt_ms = ms
            self._stalled_latch = False
            self._failures = 0
            self._last_valid = now
        else:
            self.timeouts_total += 1
            self._failures += 1
            if ms > self._stall_threshold_ms(cls):
                self._stalled_latch = True

    def abort(self) -> None:
        """Forget the in-flight transaction without counting it (a non-timeout failure)."""
        self._in_flight = None

    def _stall_threshold_ms(self, cls: str) -> float:
        ewma = self._stats(cls).ewma_ms or 0.0
        return max(STALL_MIN_MS, STALL_FACTOR * ewma)

    # -- level ----------------------------------------------------------------------------

    def level(self, now: float) -> str:
        return self._level_and_class(now)[0]

    def _level_and_class(self, now: float) -> tuple[str, str]:
        if self._in_flight is not None:
            started, cls = self._in_flight
            if (now - started) * 1000.0 > self._stall_threshold_ms(cls):
                self._stalled_latch = True
        if self._stalled_latch:
            return "stalled", self._in_flight[1] if self._in_flight else self._last_class
        lo, bl = self._trackers[OP].level, self._trackers[BLOCK].level
        if bl > lo:
            decided = BLOCK
        elif lo > bl:
            decided = OP
        else:
            decided = self._last_class
        return LEVELS[max(lo, bl)], decided

    # -- timeouts / heartbeat -----------------------------------------------------------

    @property
    def adaptive(self) -> bool:
        return self.is_ble or self.simulated

    def timeout_s(self, cls: str) -> float | None:
        """Adaptive transaction timeout; None for USB/hid, which keep their fixed ones."""
        if not self.adaptive:
            return None
        stats = self._stats(cls)
        p95 = stats.p95_ms
        if stats.samples < TIMEOUT_MIN_SAMPLES or p95 is None:
            return TIMEOUT_CEIL_S
        return min(TIMEOUT_CEIL_S, max(TIMEOUT_FLOOR_S, (4 * p95 + 1000.0) / 1000.0))

    def heartbeat_interval_s(self) -> float:
        if self.is_ble:
            ewma = self.block.ewma_ms or 0.0
            return min(BLE_HEARTBEAT_MAX_S, max(BLE_HEARTBEAT_MIN_S, 3 * ewma / 1000.0))
        ewma = self.op.ewma_ms or 0.0
        return min(USB_HEARTBEAT_MAX_S, max(USB_HEARTBEAT_MIN_S, 2 * ewma / 1000.0))

    # -- loss -------------------------------------------------------------------------------

    def lost(self, now: float) -> str | None:
        """`no_reply` (BLE rule), `timeout` (USB rule) or None. A single timeout never loses."""
        if self.is_ble:
            if self._failures >= BLE_LOSS_FAILURES and now - self._last_valid >= BLE_LOSS_SILENCE_S:
                return "no_reply"
            return None
        return "timeout" if self._failures >= USB_LOSS_TIMEOUTS else None

    # -- stats ---------------------------------------------------------------------------------

    def stats(
        self,
        now: float,
        *,
        queue_depth: int = 0,
        stale_frames: int = 0,
        reconnects: int = 0,
        mtu: int | None = None,
        mtu_low_below: int = 185,
    ) -> dict[str, Any]:
        level, decided = self._level_and_class(now)
        ewma = self._stats(decided).ewma_ms
        cls = self._in_flight[1] if self._in_flight else self._last_class
        timeout = self.timeout_s(cls)
        return {
            "transport": self.kind,
            "level": level,
            "level_class": decided,
            "rtt_ms": None if ewma is None else round(ewma),
            "op": self.op.as_dict(),
            "block": self.block.as_dict(),
            "in_flight_ms": (
                None if self._in_flight is None else round((now - self._in_flight[0]) * 1000.0)
            ),
            "queue_depth": queue_depth,
            "timeout_ms": None if timeout is None else round(timeout * 1000),
            "heartbeat_interval_ms": round(self.heartbeat_interval_s() * 1000),
            "timeouts_total": self.timeouts_total,
            "stale_frames": stale_frames,
            "reconnects": reconnects,
            "mtu": mtu,
            "mtu_low": mtu is not None and mtu < mtu_low_below,
            "simulated": self.simulated,
        }


_MAC = re.compile(r"\b(?:[0-9A-Fa-f]{2}:){4}([0-9A-Fa-f]{2}:[0-9A-Fa-f]{2})\b")
_UUID = re.compile(
    r"\b[0-9A-Fa-f]{8}-(?:[0-9A-Fa-f]{4}-){3}[0-9A-Fa-f]{8}([0-9A-Fa-f]{4})\b"
)


def shorten_addresses(text: str) -> str:
    """BLE addresses appear in logs as their last two octets (UUIDs: last 4 characters)."""
    return _UUID.sub(r"…\1", _MAC.sub(r"…:\1", text))


class LinkLog:
    """Ring buffer of the last 300 link lines for `link.log` (and the dialog's Copy log)."""

    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._lines: deque[str] = deque(maxlen=LOG_LINES)
        self._sink: Any = None

    def set_sink(self, path: Any) -> None:
        """Also append every line to a file (VM scenarios read the packets from it)."""
        self._sink = open(path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115

    def add(self, text: str) -> None:
        t = self._clock()
        h, rem = divmod(t % 86400.0, 3600.0)
        m, s = divmod(rem, 60.0)
        line = f"{int(h):02d}:{int(m):02d}:{s:06.3f} {shorten_addresses(text)}"
        self._lines.append(line)
        if self._sink is not None:
            try:
                self._sink.write(line + "\n")
            except OSError:
                self._sink = None

    def lines(self, max_lines: int = LOG_LINES) -> list[str]:
        out = list(self._lines)
        return out[-max_lines:] if max_lines < len(out) else out



CAUSES = {
    "lost": "os_disconnect",  # the OS / bleak disconnect signal, or LinkLost from a transaction
    "timeout": "failure_count",  # USB: 3 timeouts in a row
    "no_reply": "silence_watchdog",  # BLE: 2 failures and 30 s without a valid reply
    "requested": "user",
}


class ConnectionEvents:
    """Disconnect/reconnect history with counters (FR-029); pure, explicit `now` (seconds).

    An outage starts at an unplanned disconnect and ends at the next `connected`; user
    disconnects are logged but never counted. `add_log` receives one line per event.
    """

    def __init__(self, add_log: Callable[[str], None]) -> None:
        self._log = add_log
        self.disconnects = 0
        self.reconnects = 0
        self._total_outage = 0.0
        self._longest = 0.0
        self._connected_at: float | None = None
        self._outage_start: float | None = None
        self._last: dict[str, Any] | None = None

    def connected(self, now: float) -> None:
        if self._outage_start is not None:
            dur = now - self._outage_start
            self.reconnects += 1
            self._total_outage += dur
            self._longest = max(self._longest, dur)
            if self._last is not None:
                self._last["reconnect_s"] = round(dur, 2)
            self._log(f"link up after {dur:.1f}s")
        else:
            self._log("link up")
        self._outage_start = None
        self._connected_at = now

    def disconnected(self, now: float, reason: str, last_rtt_ms: float | None) -> None:
        if self._connected_at is None:
            return
        cause = CAUSES.get(reason, "os_disconnect")
        uptime = now - self._connected_at
        self._connected_at = None
        rtt = "n/a" if last_rtt_ms is None else f"{last_rtt_ms:.0f}ms"
        self._log(f"link down cause={cause} uptime={uptime:.1f}s last_rtt={rtt}")
        self._last = {
            "cause": cause,
            "uptime_s": round(uptime, 2),
            "rtt_ms": None if last_rtt_ms is None else round(last_rtt_ms),
            "reconnect_s": None,
        }
        if cause != "user":
            self.disconnects += 1
            self._outage_start = now
        else:
            self._outage_start = None

    def attempt_failed(self, reason: str) -> None:
        self._log(f"connect attempt failed ({reason})")

    def snapshot(self, now: float) -> dict[str, Any]:
        longest = self._longest
        if self._outage_start is not None:
            longest = max(longest, now - self._outage_start)
        avg = self._total_outage / self.reconnects if self.reconnects else None
        has_outage = bool(self.reconnects) or self._outage_start is not None
        return {
            "disconnects": self.disconnects,
            "reconnects": self.reconnects,
            "avg_reconnect_s": None if avg is None else round(avg, 2),
            "longest_outage_s": round(longest, 2) if has_outage else None,
            "uptime_s": None if self._connected_at is None else round(now - self._connected_at, 2),
            "last": None if self._last is None else dict(self._last),
        }

    def summary_lines(self, now: float) -> list[str]:
        s = self.snapshot(now)

        def fmt(v: float | None) -> str:
            return "n/a" if v is None else f"{v:.1f} s"

        return [
            "connection summary:",
            f"  disconnects {s['disconnects']}, reconnects {s['reconnects']}",
            f"  avg reconnect {fmt(s['avg_reconnect_s'])}, "
            f"longest outage {fmt(s['longest_outage_s'])}",
        ]
