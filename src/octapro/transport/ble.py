"""BLE transport — the OctaPro `0xAE00` GATT vendor-serial bridge.

The device's Bluetooth control path (docs/findings/BLE.md) carries the same
`e0 a2 …` protocol as USB HID: write the short (unpadded) packet to
characteristic `AE10` with response, and reassemble `AE02` notifications into
the response. Distilled from `scripts/ble_probe.py` (read) and
`scripts/ble_mute_test.py` (write), both live-verified 2026-07-12.

Semantics (feature 007, FR-006): a *read* (READ_BLOCK, CMD 0x04 queries) waits for the
reassembled, validated `e0 a2` frame; a *write* completes when the GATT write-with-response is
acknowledged and returns a synthetic USB-layout ACK. Whether the amp sends anything else for
every write is unverified on hardware (the owner's field-tested Android app only ever saw ACK
frames for the commands it sends); a stray frame is discarded and counted as stale.

`bleak` is only imported lazily inside `open()` so importing this module (and
running the test suite) never requires the optional `ble` extra — mirrors
`transport/hid.py`'s lazy `pyusb` import.
"""

import asyncio
import contextlib
import logging
import threading
from collections.abc import Callable
from typing import Any

from octapro.errors import (
    AdapterOff,
    BleUnavailable,
    DeviceNotFound,
    LinkLost,
    OctaProError,
    ParseError,
    PermissionDenied,
    TransportTimeout,
)
from octapro.logging import warn_unknown
from octapro.protocol.constants import BLE_KEEPALIVE_INTERVAL_S
from octapro.protocol.packet import build_session_open
from octapro.transport.base import KeepaliveMixin
from octapro.transport.ble_frame import (
    SYNTHETIC_ACK,
    ExpectedReply,
    Reassembler,
    channel_trailer_ok,
    expected_reply,
    normalize_response,
)
from octapro.transport.linksim import Pacer, RealClock, SimClock

log = logging.getLogger("octapro.transport")

DEVICE_NAME = "AB OctaPro BLE"

WRITE_CHAR = "0000ae10-0000-1000-8000-00805f9b34fb"
NOTIFY_CHAR = "0000ae02-0000-1000-8000-00805f9b34fb"

_CONNECT_TIMEOUT_S = 10.0
# CLI default for one GATT write acknowledgement / one reply (the desktop app's adaptive timeout
# replaces it through `timeout_provider`). 8 s is the owner's Android app's field-tested value
# (research R4/R12): the real amp now and then answers slowly even at close range.
DEFAULT_TIMEOUT_S = 8.0
# Pause after the session-open write so the device has settled before the next command
# (scripts/ble_probe.py uses the same delay).
_SETTLE_S = 0.4
# Late frames of a timed-out request are given this long to arrive (and be discarded).
_DRAIN_S = 0.3
MTU_WARN_BELOW = 185


def short_address(address: str) -> str:
    """Address as shown in logs: the last two octets only (macOS UUIDs: the last 4 chars)."""
    parts = address.split(":")
    if len(parts) >= 2:
        return "…:" + ":".join(parts[-2:])
    return "…" + address[-4:]


# bleak's BleakBluetoothNotAvailableReason member name -> (typed error, data.reason)
_BLEAK_REASONS: dict[str, tuple[type[AdapterOff] | type[PermissionDenied], str]] = {
    "DENIED_BY_USER": (PermissionDenied, "denied"),
    "DENIED_BY_SYSTEM": (PermissionDenied, "restricted"),
    "DENIED_BY_UNKNOWN": (PermissionDenied, "unknown"),
    "POWERED_OFF": (AdapterOff, "powered_off"),
    "NO_BLUETOOTH": (AdapterOff, "no_adapter"),
    "NO_BLE_CENTRAL_ROLE": (AdapterOff, "no_central"),
    "UNKNOWN": (AdapterOff, "unknown"),
}


def map_bleak_error(exc: BaseException, address: str | None = None) -> OctaProError:
    """Map a bleak/OS exception to one of our typed errors (class name first, then message)."""
    if isinstance(exc, OctaProError):
        return exc
    name = type(exc).__name__.lower()
    msg = str(exc)
    low = msg.lower()
    where = f" ({short_address(address)})" if address else ""
    reason_name = getattr(getattr(exc, "reason", None), "name", None)
    if isinstance(reason_name, str) and reason_name in _BLEAK_REASONS:
        cls, reason = _BLEAK_REASONS[reason_name]
        text = (
            f"Bluetooth access was denied: {msg}"
            if cls is PermissionDenied
            else f"Bluetooth is off or no adapter was found: {msg}"
        )
        return cls(text, reason=reason)
    off_words = (
        "no bluetooth adapter",
        "adapter is powered off",
        "turned off",
        "powered off",
        "notready",
        "not ready",
        "bluetooth is off",
        "adapter not found",
        "no adapters",
        # Linux without BlueZ / its D-Bus socket
        "serviceunknown",
        "d-bus system",
        "system_bus",
    )
    if (
        isinstance(exc, FileNotFoundError | ConnectionRefusedError)
        or "notavailable" in name
        or any(k in low for k in off_words)
    ):
        no_adapter_words = (
            "no bluetooth adapter",
            "adapter not found",
            "no adapters",
            "serviceunknown",
            "d-bus system",
            "system_bus",
        )
        reason = (
            "no_adapter"
            if isinstance(exc, FileNotFoundError | ConnectionRefusedError)
            or any(k in low for k in no_adapter_words)
            else "powered_off"
        )
        return AdapterOff(f"Bluetooth is off or no adapter was found: {msg}", reason=reason)
    if any(
        k in low
        for k in ("permission", "not authorized", "unauthorized", "access denied", "denied",
                  "notpermitted", "not permitted")
    ):
        return PermissionDenied(f"Bluetooth access was denied: {msg}", reason="denied")
    return DeviceNotFound(f"Could not connect to BLE device{where}: {msg}")


def _import_bleak() -> Any:
    try:
        import bleak
    except ImportError as e:
        raise BleUnavailable(
            "The 'bleak' package is not available.\n  Install the BLE extra:  uv sync --extra ble"
        ) from e
    return bleak


class BleTransport(KeepaliveMixin):
    """Talks to the device over the `AE00` BLE GATT bridge.

    `bleak` is async-only, so this runs its own asyncio event loop on a
    background thread; `transact()` marshals each call onto that loop and
    blocks the caller until the operation is done, giving the same synchronous
    `transact(payload) -> bytes` contract as `HidTransport`.
    """

    kind = "ble"
    keepalive_interval_s = BLE_KEEPALIVE_INTERVAL_S

    def __init__(
        self,
        address: str | None = None,
        name: str = DEVICE_NAME,
        clock: SimClock | None = None,
    ) -> None:
        super().__init__()
        self._address = address
        self._name = name
        self._clock: SimClock = clock or RealClock()
        self._client: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread: threading.Thread | None = None
        self._event: asyncio.Event | None = None
        self._rlock = threading.Lock()  # guards the reassembler and `_frame`
        self._frame: bytes | None = None
        self._reasm = Reassembler(on_event=self._emit)
        self._pacer = Pacer(self._clock)
        self._lost = False
        self._long_write_warned = False
        self.retries = 0
        # hooks, set by the engine/CLI
        self.timeout_provider: Callable[[bytes], float] | None = None
        self.on_lost: Callable[[str], None] | None = None
        self.event_sink: Callable[[str], None] | None = None

    # ------------------------------------------------------------------
    # Introspection
    # ------------------------------------------------------------------

    @property
    def mtu(self) -> int | None:
        mtu = getattr(self._client, "mtu_size", None)
        return int(mtu) if isinstance(mtu, int) else None

    @property
    def stale_frames(self) -> int:
        return self._reasm.stale_frames

    @property
    def address(self) -> str | None:
        return self._address

    def _emit(self, text: str) -> None:
        if self.event_sink is not None:
            self.event_sink(text)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def open(self) -> None:
        bleak = _import_bleak()

        self._loop = asyncio.new_event_loop()
        loop = self._loop
        self._loop_thread = threading.Thread(
            target=loop.run_forever, daemon=True, name="octapro-ble-loop"
        )
        self._loop_thread.start()
        self._lost = False

        async def _connect() -> None:
            self._event = asyncio.Event()
            address = self._address
            if address is None:
                try:
                    device = await bleak.BleakScanner.find_device_by_name(
                        self._name, timeout=_CONNECT_TIMEOUT_S
                    )
                except Exception as e:
                    raise map_bleak_error(e) from e
                if device is None:
                    raise DeviceNotFound(
                        f"No BLE peripheral named {self._name!r} found. "
                        "Run `octaproctl ble scan` and `octaproctl ble connect`, "
                        "or pass an explicit address."
                    )
                address = device.address
                self._address = address
            client = bleak.BleakClient(
                address, timeout=_CONNECT_TIMEOUT_S, disconnected_callback=self._on_disconnect
            )
            try:
                # bleak's `timeout` kwarg only bounds device *discovery*, not
                # the connect attempt itself — on the BlueZ backend a
                # nonexistent/unreachable address can otherwise hang far
                # longer than _CONNECT_TIMEOUT_S (observed: past 60s). Wrap
                # explicitly for a hard, predictable deadline.
                await asyncio.wait_for(client.connect(), timeout=_CONNECT_TIMEOUT_S)
            except TimeoutError as e:
                raise DeviceNotFound(
                    f"Timed out connecting to BLE device {short_address(address)} "
                    f"(no response within {_CONNECT_TIMEOUT_S:.0f}s)"
                ) from e
            except Exception as e:
                raise map_bleak_error(e, address) from e
            self._client = client
            try:
                await client.start_notify(NOTIFY_CHAR, self._on_notify)
            except Exception as e:
                with contextlib.suppress(Exception):
                    await client.disconnect()
                self._client = None
                raise map_bleak_error(e, address) from e

        try:
            self._run_coro(_connect())
        except BaseException:
            self._shutdown_loop()
            raise
        log.debug("Opened BLE device %s", short_address(self._address or self._name))
        mtu = self.mtu
        if mtu is not None and mtu < MTU_WARN_BELOW:
            warn_unknown(
                "ble_mtu_low", mtu,
                f"ATT MTU below {MTU_WARN_BELOW}; a 246-byte channel read needs many chunks",
            )
        # The device refuses READ_BLOCK with an ee55 ACK until this is sent. Session-open is a
        # write: it completes on the GATT acknowledgement (no data frame to wait for).
        self._send(bytes(build_session_open()).ljust(256, b"\x00"))
        self._clock.sleep(_SETTLE_S)
        log.debug("Session open sent")

    def _shutdown_loop(self) -> None:
        if self._loop is not None:
            loop = self._loop
            loop.call_soon_threadsafe(loop.stop)
            if self._loop_thread:
                self._loop_thread.join(timeout=2.0)
            self._loop = None
            self._loop_thread = None

    def close(self) -> None:
        self._stop_keepalive()
        if self._client is not None and self._loop is not None:
            client = self._client

            async def _bye() -> None:
                with contextlib.suppress(Exception):
                    await client.stop_notify(NOTIFY_CHAR)
                with contextlib.suppress(Exception):
                    await client.disconnect()

            with contextlib.suppress(Exception):
                self._run_coro(_bye())
            self._client = None
        if self._loop is not None:
            self._shutdown_loop()
            log.debug("BLE device closed")

    def __enter__(self) -> "BleTransport":
        self.open()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Callbacks (loop thread)
    # ------------------------------------------------------------------

    def _on_disconnect(self, _client: Any) -> None:
        if not self._lost:
            self._lost = True
            self._emit("disconnected (callback)")
            if self.on_lost is not None:
                self.on_lost("lost")

    def _on_notify(self, _sender: Any, data: bytearray) -> None:
        with self._rlock:
            frame = self._reasm.feed(bytes(data), self._clock.now())
            if frame is not None:
                self._frame = frame
                if self._event is not None:
                    self._event.set()

    # ------------------------------------------------------------------
    # I/O
    # ------------------------------------------------------------------

    def _run_coro(self, coro: Any) -> Any:
        assert self._loop is not None
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        return future.result()

    def _timeout_for(self, payload: bytes) -> float:
        if self.timeout_provider is not None:
            return self.timeout_provider(payload)
        return DEFAULT_TIMEOUT_S

    @staticmethod
    def _short(payload: bytes) -> bytes:
        """The packet as written to AE10: unpadded, never shorter than its length field says.

        (Plain `rstrip` would also cut meaningful trailing zero bytes, e.g. a 0x00 checksum.)
        """
        need = int.from_bytes(payload[2:4], "little") + 4
        short = payload.rstrip(b"\x00")
        return short if len(short) >= need else bytes(payload[:need])

    def _send(self, payload: bytes) -> bytes | None:
        """One paced operation; returns the reply frame for a read, None for a write."""
        assert len(payload) == 256, f"payload must be 256 bytes, got {len(payload)}"
        short = self._short(payload)
        exp = expected_reply(payload)
        timeout = self._timeout_for(payload)
        mtu = self.mtu
        if mtu is not None and len(short) > mtu - 3 and not self._long_write_warned:
            self._long_write_warned = True
            warn_unknown("ble_long_write", len(short), f"request longer than mtu-3 ({mtu - 3})")
        if self._lost:
            raise LinkLost("BLE link lost")
        self._pacer.before_op()
        self._pacer.start_op()
        try:
            frame: bytes | None = self._run_coro(self._op(short, exp, timeout))
        except TransportTimeout as e:
            self._emit(f"timeout: {e}")
            self._clock.sleep(_DRAIN_S)
            with self._rlock:
                self._reasm.reset()
            raise
        except OctaProError:
            raise
        except Exception as e:
            if self._lost:
                raise LinkLost("BLE link lost") from e
            raise map_bleak_error(e, self._address) from e
        finally:
            self._pacer.after_op()
        return frame

    async def _op(self, short: bytes, exp: ExpectedReply, timeout: float) -> bytes | None:
        assert self._event is not None and self._client is not None
        with self._rlock:
            self._frame = None
            self._reasm.start(exp, self._clock.now(), timeout)
        self._event.clear()
        try:
            await asyncio.wait_for(
                self._client.write_gatt_char(WRITE_CHAR, short, response=True), timeout=timeout
            )
        except TimeoutError as e:
            raise TransportTimeout(f"GATT write not acknowledged within {timeout:.1f} s") from e
        if exp.kind == "write":
            return None
        try:
            await asyncio.wait_for(self._event.wait(), timeout=timeout)
        except TimeoutError as e:
            mtu = self.mtu
            low_mtu = mtu is not None and mtu < MTU_WARN_BELOW
            hint = f" (ATT MTU {mtu}, below {MTU_WARN_BELOW})" if low_mtu else ""
            partial = self._reasm.partial_bytes
            raise TransportTimeout(
                f"No reply within {timeout:.1f} s{hint}; {partial} partial bytes buffered"
            ) from e
        return self._frame

    def transact(self, payload: bytes) -> bytes:
        """Atomic operation protected by the lock (keepalive-safe).

        Accepts the same 256-byte zero-padded payload as `HidTransport`. A write returns the
        synthetic USB-layout ACK once the GATT write is acknowledged; a read returns the reply
        re-packed to the USB `InPacket` byte layout (see `ble_frame.normalize_response`).
        """
        with self._lock:
            for attempt in range(2):
                frame = self._send(payload)
                if frame is None:
                    return SYNTHETIC_ACK
                if channel_trailer_ok(frame):
                    return normalize_response(frame)
                if attempt == 0:
                    self.retries += 1
                warn_unknown("ble_bad_trailer", frame[:8].hex(), f"attempt {attempt + 1}")
                self._emit("bad channel trailer, retrying" if attempt == 0 else "bad trailer")
            raise ParseError("channel block trailer mismatch after retry")
