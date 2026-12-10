"""Keepalive poller: the engine's heartbeat and the source of `event.knob`.

One daemon thread sends the keepalive every `interval_s`. The reply echoes the master volume
and input source, so the same transaction yields the knob event. Requests from the client go
through the transport's own lock, so a keepalive never interleaves with a request. Three
keepalive timeouts in a row mean the device is gone (`on_lost("timeout")`).
"""

import logging
import threading
from collections.abc import Callable

from octapro.errors import TransportTimeout
from octapro.logging import warn_unknown
from octapro.protocol.knob_vol import db_to_knob
from octapro.protocol.packet import (
    build_keepalive,
    parse_keepalive_knob_vol,
    parse_keepalive_source,
)

log = logging.getLogger("octapro.engine")

MAX_TIMEOUTS = 3
_SOURCES = {0: "high_level", 1: "low_level", 2: "optical", 3: "usb_audio"}


def source_name(source: int) -> str:
    return _SOURCES.get(source, "unknown")


class Poller:
    def __init__(
        self,
        transact: Callable[[bytes], bytes],
        emit: Callable[[str, dict], None],
        interval_s: float,
        topics: Callable[[], set[str]],
        on_lost: Callable[[str], None],
    ) -> None:
        self._transact = transact
        self._emit = emit
        self._interval = interval_s
        self._topics = topics
        self._on_lost = on_lost
        self._timeouts = 0
        self._last: tuple[float, int] | None = None
        self._tick_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def reset(self) -> None:
        """Forget the last emitted knob value so the next tick emits again."""
        self._last = None

    def tick(self) -> None:
        """One keepalive transaction; emits `event.knob` on change."""
        with self._tick_lock:
            try:
                resp = self._transact(bytes(build_keepalive()))
            except TransportTimeout:
                self._timeouts += 1
                log.warning("keepalive timeout (%d/%d)", self._timeouts, MAX_TIMEOUTS)
                if self._timeouts >= MAX_TIMEOUTS:
                    self._timeouts = 0
                    self._on_lost("timeout")
                return
            except Exception as exc:
                log.warning("keepalive error: %s", exc)
                return
            self._timeouts = 0
            volume, _ok = parse_keepalive_knob_vol(resp)
            source = parse_keepalive_source(resp)
            if source not in _SOURCES:
                warn_unknown("engine_source_id", f"0x{source:02x}", "keepalive byte 11")
            key = (round(volume, 2), source)
            if "knob" in self._topics() and key != self._last:
                self._last = key
                step, exact = db_to_knob(volume)
                self._emit("event.knob", {
                    "volume_db": key[0], "knob_step": step, "knob_exact": exact,
                    "source": source, "source_name": source_name(source),
                })

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="octapro-poller")
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.wait(self._interval):
            self.tick()

    def stop(self) -> None:
        self._stop.set()
        t, self._thread = self._thread, None
        if t is not None and t is not threading.current_thread():
            t.join(timeout=2.0)
