"""Link simulator: clocks, `LinkProfile`, `LatencyTransport` and the `ble-sim` transport.

Everything here is deterministic for a seed and runs on an injectable clock, so engine tests
drive hours of simulated link behaviour without sleeping (`VirtualClock.sleep` just advances
time). Nothing imports `bleak`.

`LinkProfile` string form: `key=value,...`. Times named `*_ms` are milliseconds, `stall_at` and
`disconnect_at` are seconds on the clock since the transport was created. Booleans are
`0/1/true/false`.

    latency_ms   round trip added to every transaction (split half before, half after)
    jitter_ms    uniform +-jitter on the round trip
    drop         probability a reply is lost (the inner transport still got the request)
    late         a lost reply is delivered during the next transaction (discarded as stale)
    dup          probability a notification chunk is delivered twice          (ble-sim)
    drop_chunk   probability a notification chunk is lost                      (ble-sim)
    echo         writes are additionally answered by an `e0 a2` echo frame     (ble-sim)
    gap_stall    a read started < 80 ms after the previous operation stalls    (ble-sim)
    slow_ack_ms  extra GATT write acknowledgement delay                        (ble-sim)
    mtu          ATT MTU, notification payload = mtu - 3                       (ble-sim)
    stall_at / stall_ms   the link freezes for stall_ms from second stall_at
    disconnect_at         the link is lost at that second
    disconnect_every      MIN..MAX (or one number) seconds: every connection lives a random time
                          in that range, then the link is lost; the draws come from one RNG seeded
                          by `seed` and shared by all connections of the profile, so the whole
                          sequence of drops is deterministic (repeated-drop mode, FR-029)
    connect_ms   opening the link takes this long (reconnect attempts are visibly slow)
    seed         RNG seed
"""

import random
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field, fields
from typing import Any, Protocol

from octapro.errors import (
    AdapterOff,
    BleUnavailable,
    DeviceNotFound,
    LinkLost,
    ParseError,
    PermissionDenied,
    TransportTimeout,
)
from octapro.protocol.packet import build_session_open
from octapro.transport.amp_state import AmpState
from octapro.transport.ble_frame import (
    SYNTHETIC_ACK,
    ExpectedReply,
    Reassembler,
    channel_trailer_ok,
    expected_reply,
    normalize_response,
    usb_response_to_frame,
)
from octapro.transport.fake import FakeTransport

PACING_GAP_S = 0.080
DEFAULT_TIMEOUT_S = 8.0

# ble-sim timing model (healthy link, BLE.md "Timing"): ~one notification per connection interval.
_ACK_S = 0.060
_CHUNK_S = 0.022

SIM_SCAN: list[dict[str, Any]] = [
    {"address": "00:00:5E:00:53:01", "name": "AB OctaPro BLE", "rssi": -58, "is_octapro": True},
    {"address": "00:00:5E:00:53:02", "name": "AB OctaPro BLE", "rssi": -81, "is_octapro": True},
    {"address": "00:00:5E:00:53:10", "name": "Other device", "rssi": -70, "is_octapro": False},
]

# `crowded` (owner field report): one amplifier, a pair of headphones, eight unnamed advertisers
# and two duplicate advertisements (same address, weaker signal) that `sort_scan` must drop.
SIM_SCAN_CROWDED: list[dict[str, Any]] = (
    [
        {"address": "00:00:5E:00:53:01", "name": "AB OctaPro BLE", "rssi": -72,
         "is_octapro": True},
        {"address": "00:00:5E:00:53:11", "name": "Headphones", "rssi": -51, "is_octapro": False},
    ]
    + [
        {"address": f"00:00:5E:00:53:{0x20 + i:02X}", "name": "", "rssi": -53 - 5 * i,
         "is_octapro": False}
        for i in range(8)
    ]
    + [
        {"address": "00:00:5E:00:53:20", "name": "", "rssi": -60, "is_octapro": False},
        {"address": "00:00:5E:00:53:01", "name": "AB OctaPro BLE", "rssi": -79,
         "is_octapro": True},
    ]
)

SIM_SCAN_OTHERS: list[dict[str, Any]] = [
    {"address": "00:00:5E:00:53:10", "name": "Other device", "rssi": -70, "is_octapro": False},
    {"address": "00:00:5E:00:53:11", "name": "Headphones", "rssi": -66, "is_octapro": False},
]

SCAN_MODES = (
    "list", "crowded", "others", "empty", "adapter_off", "no_adapter", "permission_denied",
    "restricted", "unavailable",
)


@dataclass(frozen=True)
class BleSimScan:
    """`<mode>[,prompt_ms=N]`: what `ble.scan` / `device.connect` answer for `ble-sim` (VM and
    tests only; engine-api.md "ble-sim scan simulation")."""

    mode: str = "list"
    prompt_ms: int = 0

    @classmethod
    def parse(cls, text: str) -> "BleSimScan":
        mode, prompt_ms = "list", 0
        for i, part in enumerate(p.strip() for p in (text or "").split(",")):
            if not part:
                continue
            if "=" in part:
                key, _, raw = part.partition("=")
                if key.strip() != "prompt_ms":
                    raise ValueError(f"unknown ble-sim scan key {key.strip()!r}")
                try:
                    prompt_ms = int(raw)
                except ValueError as e:
                    raise ValueError(f"bad prompt_ms {raw!r}") from e
                if prompt_ms < 0:
                    raise ValueError("prompt_ms must be >= 0")
            elif i == 0:
                if part not in SCAN_MODES:
                    raise ValueError(
                        f"unknown ble-sim scan mode {part!r} (one of {', '.join(SCAN_MODES)})"
                    )
                mode = part
            else:
                raise ValueError(f"ble-sim scan entry {part!r} is not key=value")
        return cls(mode, prompt_ms)

    def _error(self) -> Exception | None:
        if self.mode == "adapter_off":
            return AdapterOff("simulated: Bluetooth is off", reason="powered_off")
        if self.mode == "no_adapter":
            return AdapterOff("simulated: no Bluetooth adapter", reason="no_adapter")
        if self.mode == "permission_denied":
            return PermissionDenied("simulated: access denied", reason="denied")
        if self.mode == "restricted":
            return PermissionDenied("simulated: access restricted", reason="restricted")
        if self.mode == "unavailable":
            return BleUnavailable("simulated: Bluetooth support is not available")
        return None

    def devices(self) -> list[dict[str, Any]]:
        """The scan answer (raw, before `sort_scan`); raises for the error modes."""
        exc = self._error()
        if exc is not None:
            raise exc
        table = {"list": SIM_SCAN, "crowded": SIM_SCAN_CROWDED, "others": SIM_SCAN_OTHERS}
        return [dict(d) for d in table.get(self.mode, [])]

    def check_connect(self) -> None:
        """Raise what `device.connect` answers in this mode (nothing for list / crowded)."""
        exc = self._error()
        if exc is not None:
            raise exc
        if self.mode in ("others", "empty"):
            raise DeviceNotFound(f"simulated: no OctaPro in range ({self.mode})")


# --- clocks ---------------------------------------------------------------------------


class SimClock(Protocol):
    def now(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class RealClock:
    def now(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)


class VirtualClock:
    """Time that only moves when someone sleeps or advances it."""

    def __init__(self, start: float = 0.0) -> None:
        self._t = float(start)
        self._lock = threading.Lock()

    def now(self) -> float:
        with self._lock:
            return self._t

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            with self._lock:
                self._t += seconds

    advance = sleep


# --- profile --------------------------------------------------------------------------


@dataclass
class LinkProfile:
    latency_ms: float = 0.0
    jitter_ms: float = 0.0
    drop: float = 0.0
    late: bool = False
    dup: float = 0.0
    drop_chunk: float = 0.0
    echo: bool = False
    gap_stall: bool = False
    slow_ack_ms: float = 0.0
    mtu: int = 185
    stall_at: float = 0.0
    stall_ms: float = 0.0
    disconnect_at: float = 0.0
    connect_ms: float = 0.0
    disconnect_every_min: float = 0.0
    disconnect_every_max: float = 0.0
    seed: int = 0
    _drops: random.Random | None = field(default=None, init=False, repr=False, compare=False)

    def next_life_s(self) -> float | None:
        """Seconds the next connection survives (repeated-drop mode), None when off."""
        if not self.disconnect_every_max:
            return None
        if self._drops is None:
            self._drops = random.Random(self.seed * 7919 + 17)
        return self._drops.uniform(self.disconnect_every_min, self.disconnect_every_max)

    @classmethod
    def parse(cls, text: str) -> "LinkProfile":
        types = {f.name: f.type for f in fields(cls) if f.init}
        types.pop("disconnect_every_min")
        types.pop("disconnect_every_max")
        kwargs: dict[str, Any] = {}
        for part in (text or "").split(","):
            part = part.strip()
            if not part:
                continue
            if "=" not in part:
                raise ValueError(f"link profile entry {part!r} is not key=value")
            key, _, raw = part.partition("=")
            key, raw = key.strip(), raw.strip()
            if key == "disconnect_every":
                try:
                    lo, _, hi = raw.partition("..")
                    kwargs["disconnect_every_min"] = float(lo)
                    kwargs["disconnect_every_max"] = float(hi or lo)
                except ValueError as e:
                    raise ValueError(f"bad value for link profile key {key!r}: {raw!r}") from e
                continue
            if key not in types:
                raise ValueError(f"unknown link profile key {key!r}")
            try:
                kind = types[key]
                if kind in ("bool", bool):
                    low = raw.lower()
                    if low not in ("0", "1", "true", "false"):
                        raise ValueError(raw)
                    kwargs[key] = low in ("1", "true")
                elif kind in ("int", int):
                    kwargs[key] = int(raw)
                else:
                    kwargs[key] = float(raw)
            except ValueError as e:
                raise ValueError(f"bad value for link profile key {key!r}: {raw!r}") from e
        p = cls(**kwargs)
        p._validate()
        return p

    def _validate(self) -> None:
        for name in ("drop", "dup", "drop_chunk"):
            if not 0.0 <= getattr(self, name) <= 1.0:
                raise ValueError(f"{name} must be 0..1")
        for name in ("latency_ms", "jitter_ms", "slow_ack_ms", "connect_ms", "stall_at", "stall_ms",
                     "disconnect_at"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be >= 0")
        if not 0 <= self.disconnect_every_min <= self.disconnect_every_max:
            raise ValueError("disconnect_every must be 0 <= MIN <= MAX")
        if self.mtu < 23 or self.mtu > 517:
            raise ValueError("mtu must be 23..517")

    def __str__(self) -> str:
        default = LinkProfile()
        out = []
        for f in fields(self):
            if not f.init or f.name.startswith("disconnect_every"):
                continue
            v = getattr(self, f.name)
            if v == getattr(default, f.name):
                continue
            if isinstance(v, bool):
                v = int(v)
            elif isinstance(v, float) and v == int(v):
                v = int(v)
            out.append(f"{f.name}={v}")
        if self.disconnect_every_max:
            lo, hi = self.disconnect_every_min, self.disconnect_every_max
            lo_s = f"{lo:g}"
            out.append(f"disconnect_every={lo_s}" + ("" if lo == hi else f"..{hi:g}"))
        return ",".join(out)


# --- helpers --------------------------------------------------------------------------


class Pacer:
    """At least `gap_s` between the end of one GATT operation and the start of the next."""

    def __init__(self, clock: SimClock, gap_s: float = PACING_GAP_S, enabled: bool = True) -> None:
        self._clock = clock
        self._gap = gap_s
        self.enabled = enabled
        self.last_end: float | None = None
        self.min_gap_s: float = float("inf")

    def gap_now(self) -> float | None:
        return None if self.last_end is None else self._clock.now() - self.last_end

    def before_op(self) -> None:
        if self.enabled and self.last_end is not None:
            wait = self._gap - (self._clock.now() - self.last_end)
            if wait > 0:
                self._clock.sleep(wait)

    def start_op(self) -> None:
        g = self.gap_now()
        if g is not None:
            self.min_gap_s = min(self.min_gap_s, g)

    def after_op(self) -> None:
        self.last_end = self._clock.now()


def _reply_frame(resp: bytes) -> bytes:
    """The BLE-layout frame (or ACK bytes) of a USB-layout reply."""
    if resp[2:4] == b"\xe0\xa2":
        return usb_response_to_frame(resp)
    return bytes(resp[2:4])


class LatencyTransport:
    """Wraps any transport and adds latency, jitter, drops, stalls and a disconnect."""

    simulated = True

    def __init__(
        self,
        inner: Any,
        profile: LinkProfile,
        clock: SimClock | None = None,
        timeout_s: float = 5.0,
    ) -> None:
        self._inner = inner
        self._profile = profile
        self._clock = clock or RealClock()
        self._rng = random.Random(profile.seed)
        self._t0 = self._clock.now()
        self._lock = threading.Lock()
        self._timeout_s = timeout_s
        self._timeout_provider: Callable[[bytes], float] | None = None
        self._on_lost: Callable[[str], None] | None = None
        self._lost = False
        life = profile.next_life_s()
        self._drop_at: float | None = None if life is None else life
        self._late: bytes | None = None
        self._stale = Reassembler()
        self._stalled_once = False
        self.stats: Counter[str] = Counter()

    # -- hooks are forwarded so a wrapped real-style transport sees them too ----------------

    @property
    def timeout_provider(self) -> Callable[[bytes], float] | None:
        return self._timeout_provider

    @timeout_provider.setter
    def timeout_provider(self, fn: Callable[[bytes], float] | None) -> None:
        self._timeout_provider = fn
        if hasattr(self._inner, "timeout_provider"):
            self._inner.timeout_provider = fn

    @property
    def on_lost(self) -> Callable[[str], None] | None:
        return self._on_lost

    @on_lost.setter
    def on_lost(self, fn: Callable[[str], None] | None) -> None:
        self._on_lost = fn
        if hasattr(self._inner, "on_lost"):
            self._inner.on_lost = fn

    # -- passthrough --------------------------------------------------------------------

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    @property
    def stale_frames(self) -> int:
        return self._stale.stale_frames + int(getattr(self._inner, "stale_frames", 0))

    def open(self) -> None:
        if self._profile.connect_ms:
            self._clock.sleep(self._profile.connect_ms / 1000.0)
        self._inner.open()

    def close(self) -> None:
        self._inner.close()

    def __enter__(self) -> "LatencyTransport":
        self.open()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def start_keepalive(self) -> None:
        self._inner.start_keepalive()

    # -- transact -----------------------------------------------------------------------

    def _timeout_for(self, payload: bytes) -> float:
        if self._timeout_provider is not None:
            return self._timeout_provider(payload)
        return self._timeout_s

    def _lose(self) -> None:
        if not self._lost:
            self._lost = True
            if self._on_lost is not None:
                self._on_lost("lost")

    def transact(self, payload: bytes) -> bytes:
        with self._lock:
            return self._transact(payload)

    def _transact(self, payload: bytes) -> bytes:
        p, clock = self._profile, self._clock
        start = clock.now()
        elapsed = start - self._t0
        if self._lost or (p.disconnect_at and elapsed >= p.disconnect_at) or (
                self._drop_at is not None and elapsed >= self._drop_at):
            self._lose()
            raise LinkLost("simulated link lost")
        # fixed draw order keeps a seed reproducible whatever the profile
        jitter = self._rng.uniform(-1.0, 1.0) * p.jitter_ms
        drop_draw = self._rng.random()
        rtt = max(0.0, p.latency_ms + jitter) / 1000.0
        if p.stall_ms and p.stall_at <= elapsed < p.stall_at + p.stall_ms / 1000.0:
            clock.sleep(p.stall_at + p.stall_ms / 1000.0 - elapsed)
            self.stats["stalls"] += 1
        clock.sleep(rtt / 2.0)
        resp: bytes = self._inner.transact(payload)
        if drop_draw < p.drop:
            self.stats["dropped"] += 1
            if p.late:
                self._late = bytes(resp)
            remaining = self._timeout_for(payload) - (clock.now() - start)
            clock.sleep(remaining)
            raise TransportTimeout("simulated reply lost")
        clock.sleep(rtt / 2.0)
        if self._late is not None:
            late, self._late = self._late, None
            self.stats["late_delivered"] += 1
            self._stale.start(expected_reply(payload), clock.now(), 1.0)
            frame = _reply_frame(late)
            if self._stale.feed(frame, clock.now()) is not None:
                return late  # the late reply happens to answer this very request
        return resp


# --- ble-sim --------------------------------------------------------------------------


class BleSimTransport:
    """An AmpState-backed BLE peripheral behind the real `Reassembler` (kind `ble-sim`).

    Reads are chunked at `mtu - 3` and fed through the reassembler like bleak notifications;
    writes are answered by a simulated GATT acknowledgement and `ee bb` frames only, as the real
    amp does according to the owner's Android app (unverified on hardware elsewhere).
    """

    kind = "ble-sim"
    simulated = True

    def __init__(
        self,
        profile: LinkProfile | None = None,
        clock: SimClock | None = None,
        *,
        pacing: bool = True,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        state: AmpState | None = None,
    ) -> None:
        self.profile = profile or LinkProfile()
        self._clock = clock or RealClock()
        self._rng = random.Random(self.profile.seed + 1)
        self._fake = FakeTransport()
        if state is not None:
            self._fake.state = state
        self.pacer = Pacer(self._clock, enabled=pacing)
        self._reasm = Reassembler()
        self._lock = threading.Lock()
        self._timeout_s = timeout_s
        self.timeout_provider: Callable[[bytes], float] | None = None
        self.on_lost: Callable[[str], None] | None = None
        self.faults: Counter[str] = Counter()
        self.retries = 0
        self.mtu: int = self.profile.mtu
        self.address = SIM_SCAN[0]["address"]
        self.sent: list[bytes] = self._fake.sent

    @staticmethod
    def scan() -> list[dict[str, Any]]:
        return [dict(d) for d in SIM_SCAN]

    @property
    def state(self) -> AmpState:
        return self._fake.state

    @property
    def stale_frames(self) -> int:
        return self._reasm.stale_frames

    @property
    def min_gap_s(self) -> float:
        return self.pacer.min_gap_s

    # -- lifecycle ----------------------------------------------------------------------

    def open(self) -> None:
        self._fake.device_count = 1
        self.transact(bytes(build_session_open()).ljust(256, b"\x00"))

    def close(self) -> None:
        self._fake.close()

    def __enter__(self) -> "BleSimTransport":
        self.open()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def start_keepalive(self) -> None:  # the engine heartbeat is a master read; nothing to run
        return None

    # -- I/O ----------------------------------------------------------------------------

    def _timeout_for(self, payload: bytes) -> float:
        if self.timeout_provider is not None:
            return self.timeout_provider(payload)
        return self._timeout_s

    def transact(self, payload: bytes) -> bytes:
        assert len(payload) == 256, f"payload must be 256 bytes, got {len(payload)}"
        length = int.from_bytes(payload[2:4], "little") + 4
        pkt = bytes(payload[:length]).ljust(256, b"\x00")
        with self._lock:
            self.pacer.before_op()
            self.pacer.start_op()
            try:
                return self._exchange(pkt)
            finally:
                self.pacer.after_op()

    def _exchange(self, pkt: bytes) -> bytes:
        exp = expected_reply(pkt)
        clock, p = self._clock, self.profile
        raw = self._fake.transact(pkt)  # applies writes, serves reads (records .sent)
        if exp.kind == "write":
            clock.sleep(_ACK_S + p.slow_ack_ms / 1000.0)
            if p.echo:
                self.faults["echo"] += 1
                # the echo notification lands in the reassembler; discarded as stale there
                self._reasm.start(exp, clock.now(), 1.0)
                self._reasm.feed(pkt[: int.from_bytes(pkt[2:4], "little") + 4], clock.now())
            return SYNTHETIC_ACK
        frame = usb_response_to_frame(raw) if raw[2:4] == b"\xe0\xa2" else b""
        for attempt in range(2):
            got = self._deliver(exp, frame, pkt)
            if got is None:
                raise TransportTimeout(
                    f"no reply from simulated BLE device (mtu {self.mtu})"
                )
            if channel_trailer_ok(got):
                return normalize_response(got)
            if attempt == 0:
                self.retries += 1
            if attempt == 1:
                raise ParseError("channel block trailer mismatch after retry")
        raise AssertionError("unreachable")  # pragma: no cover

    def _deliver(self, exp: ExpectedReply, frame: bytes, pkt: bytes) -> bytes | None:
        """Chunk `frame` into notifications and feed them; None if no frame completed."""
        clock, p = self._clock, self.profile
        timeout = self._timeout_for(pkt)
        start = clock.now()
        self._reasm.start(exp, start, timeout)
        size = max(1, self.mtu - 3)
        chunks = [frame[i : i + size] for i in range(0, len(frame), size)] if frame else []
        gap = self.pacer.gap_now()
        if p.gap_stall and gap is not None and gap < PACING_GAP_S - 1e-9 and len(chunks) > 1:
            self.faults["gap_stall"] += 1
            chunks = chunks[: len(chunks) // 2]
        for chunk in chunks:
            clock.sleep(_CHUNK_S)
            if p.drop_chunk and self._rng.random() < p.drop_chunk:
                self.faults["drop_chunk"] += 1
                continue
            copies = 2 if (p.dup and self._rng.random() < p.dup) else 1
            if copies == 2:
                self.faults["dup"] += 1
            for _ in range(copies):
                got = self._reasm.feed(chunk, clock.now())
                if got is not None:
                    return got
        # never completed: the caller's clock runs out
        remaining = timeout - (clock.now() - start)
        clock.sleep(max(0.0, remaining))
        return None
