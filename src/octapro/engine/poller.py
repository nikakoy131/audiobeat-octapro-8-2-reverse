"""Heartbeat and the source of `event.knob`.

`Poller.tick()` is one heartbeat transaction; the engine schedules it as the lowest-priority job
(P3) of the device scheduler, so it never interleaves with a request. USB/hid send the `a515`
keepalive: its reply echoes the master volume and the input source. BLE sends no `a515`; the
heartbeat is a master READ_BLOCK, whose float [9:13] is the same volume (the input source is not
in that block, so the last known one is reused: a documented limit). Loss detection lives in
`octapro.engine.linkhealth`, fed by the engine's transaction wrapper, not here.
"""

import logging
from collections.abc import Callable

from octapro.logging import warn_unknown
from octapro.protocol.channel import parse_master_block
from octapro.protocol.knob_vol import db_to_knob
from octapro.protocol.packet import (
    InPacket,
    build_keepalive,
    build_read_channel,
    parse_keepalive_knob_vol,
    parse_keepalive_source,
)

log = logging.getLogger("octapro.engine")

_SOURCES = {0: "high_level", 1: "low_level", 2: "optical", 3: "usb_audio"}


def source_name(source: int) -> str:
    return _SOURCES.get(source, "unknown")


class Poller:
    def __init__(
        self,
        transact: Callable[[bytes], bytes],
        emit: Callable[[str, dict], None],
        topics: Callable[[], set[str]],
        mode: str = "keepalive",
        source_hint: Callable[[], int] = lambda: 0,
    ) -> None:
        if mode not in ("keepalive", "master"):
            raise ValueError("mode must be keepalive or master")
        self._transact = transact
        self._emit = emit
        self._topics = topics
        self.mode = mode
        self._source_hint = source_hint
        self._last: tuple[float, int] | None = None

    def reset(self) -> None:
        """Forget the last emitted knob value so the next tick emits again."""
        self._last = None

    def packet(self) -> bytes:
        return bytes(build_keepalive() if self.mode == "keepalive" else build_read_channel(0))

    def tick(self) -> None:
        """One heartbeat transaction; emits `event.knob` on change. Failures are only logged
        (the engine's transaction wrapper already counted them for the loss rules)."""
        try:
            resp = self._transact(self.packet())
        except Exception as exc:
            log.warning("heartbeat failed: %s", exc)
            return
        if self.mode == "keepalive":
            volume, _ok = parse_keepalive_knob_vol(resp)
            source = parse_keepalive_source(resp)
            if source not in _SOURCES:
                warn_unknown("engine_source_id", f"0x{source:02x}", "keepalive byte 11")
        else:
            ip = InPacket(resp)
            volume = parse_master_block(ip.data[: ip.data_len]).volume_db
            source = self._source_hint()
        key = (round(volume, 2), source)
        if "knob" in self._topics() and key != self._last:
            self._last = key
            step, exact = db_to_knob(volume)
            self._emit("event.knob", {
                "volume_db": key[0], "knob_step": step, "knob_exact": exact,
                "source": source, "source_name": source_name(source),
            })
