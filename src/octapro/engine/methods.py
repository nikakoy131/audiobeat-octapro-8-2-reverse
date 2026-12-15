"""Engine method table (contracts/engine-api.md, api_version 1).

Every write uses the existing builder named in the contract; the engine never builds packets
itself. Writes are sent immediately (no --commit) but the builders still enforce the vendor
app's value ranges, and channel 0 is not addressable by any write except the master volume.
"""

import hashlib
import importlib
import logging
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from octapro import __version__, config
from octapro.engine import API_VERSION, rpc, serialize
from octapro.engine.linkhealth import (
    BLE_KINDS,
    ConnectionEvents,
    LinkHealth,
    LinkLog,
    class_of_request,
)
from octapro.engine.poller import Poller
from octapro.engine.scheduler import P0, P1, P2, Job, Scheduler
from octapro.errors import (
    AdapterOff,
    BleUnavailable,
    DeviceNotFound,
    LinkLost,
    PermissionDenied,
    TransportTimeout,
    UnsupportedTransport,
    UsbLibraryMissing,
)
from octapro.logging import warn_unknown
from octapro.protocol import packet as P
from octapro.protocol.channel import parse_channel_block, parse_master_block
from octapro.protocol.constants import EQ_RESET_ALL, ROUTING_CROSSPOINTS, speaker_type_code
from octapro.transport import usbbackend
from octapro.transport.base import Transport
from octapro.transport.linksim import (
    BleSimScan,
    BleSimTransport,
    LatencyTransport,
    LinkProfile,
    RealClock,
    SimClock,
)

Params = dict[str, Any]
TransportFactory = Callable[[str, int], Transport]
ReplyFn = Callable[[Any, rpc.RpcError | None], None]

TOPICS = ("knob", "connection", "progress", "link")
LOCAL_METHODS = frozenset({
    "engine.hello", "engine.shutdown", "device.status", "link.stats", "link.log",
    "requests.cancel", "events.subscribe", "settings.get", "settings.set", "device.list",
})
NOISE_GATE_RANGE_DB = (-100.0, 0.0)  # engine window (research.md C8), not a device limit
_TYPE_CODES = {"lr": 0, "bessel": 1, "butterworth": 2}


def default_factory(kind: str, index: int) -> Transport:
    """Construct (not open) the transport for a kind accepted by `device.connect`."""
    if kind == "usb":
        from octapro.transport.hid import HidTransport

        return HidTransport(device_index=index)
    if kind == "hid":
        from octapro.transport.oshid import HidLayerTransport

        return HidLayerTransport(device_index=index)
    from octapro.transport.fake import FakeTransport

    return FakeTransport(device_index=index)


TRANSPORT_KINDS = ("usb", "hid", "fake", "ble", "ble-sim")
SIM_ALLOWED_KINDS = ("fake", "hid", "ble-sim")
_BLE_BACKENDS = {"linux": "bluezdbus", "darwin": "corebluetooth", "win32": "winrt"}


def ble_availability() -> Params:
    """`engine.hello.ble`: lazy import of bleak and its platform backend; never touches an
    adapter, scans or triggers an OS permission prompt."""
    backend = _BLE_BACKENDS.get(sys.platform)
    try:
        importlib.import_module("bleak")
        if backend is None:
            raise ImportError(f"no bleak backend for platform {sys.platform}")
        importlib.import_module(f"bleak.backends.{backend}.client")
    except Exception as exc:  # ImportError, or a backend failing on a missing OS library
        return {"available": False, "backend": None, "error": f"{type(exc).__name__}: {exc}"}
    return {"available": True, "backend": backend, "error": None}


def _is_octapro(name: str | None) -> bool:
    return bool(name) and (name or "").startswith("AB OctaPro")


def sort_scan(devices: list[Params]) -> list[Params]:
    """One entry per address (strongest rssi, first non-empty name), then OctaPro first, then
    signal strength (strongest first, unknown last), ties by address."""
    by_addr: dict[str, Params] = {}
    for dev in devices:
        cur = by_addr.get(dev["address"])
        if cur is None:
            by_addr[dev["address"]] = dict(dev)
            continue
        if not cur["name"] and dev["name"]:
            cur["name"] = dev["name"]
        if dev["rssi"] is not None and (cur["rssi"] is None or dev["rssi"] > cur["rssi"]):
            cur["rssi"] = dev["rssi"]
        cur["is_octapro"] = cur["is_octapro"] or dev["is_octapro"]
    return sorted(by_addr.values(), key=lambda d: (
        not d["is_octapro"], -(d["rssi"] if d["rssi"] is not None else -1000), d["address"]))


def _with_reason(exc: AdapterOff | PermissionDenied) -> Params:
    data: Params = {"detail": str(exc)}
    if exc.reason:
        data["reason"] = exc.reason
    return data


def map_exception(exc: Exception) -> rpc.RpcError:
    """Translate a core exception to the engine's error codes."""
    if isinstance(exc, rpc.RpcError):
        return exc
    if isinstance(exc, BleUnavailable):
        return rpc.RpcError(rpc.BLE_UNAVAILABLE, data={"detail": str(exc)})
    if isinstance(exc, AdapterOff):
        return rpc.RpcError(rpc.ADAPTER_OFF, data=_with_reason(exc))
    if isinstance(exc, PermissionDenied):
        return rpc.RpcError(rpc.PERMISSION_DENIED, data=_with_reason(exc))
    if isinstance(exc, LinkLost):
        return rpc.RpcError(rpc.NOT_CONNECTED, data={"detail": str(exc)})
    if isinstance(exc, UsbLibraryMissing):
        return rpc.RpcError(rpc.USB_LIBRARY_MISSING, data={"detail": str(exc)})
    if isinstance(exc, DeviceNotFound):
        return rpc.RpcError(rpc.DEVICE_NOT_FOUND, data={"detail": str(exc)})
    if isinstance(exc, TransportTimeout):
        return rpc.RpcError(rpc.TIMEOUT, data={"detail": str(exc)})
    if isinstance(exc, UnsupportedTransport):
        return rpc.RpcError(rpc.UNSUPPORTED_TRANSPORT, data={"detail": str(exc)})
    if isinstance(exc, ValueError):
        return rpc.RpcError(rpc.OUT_OF_RANGE, data={"message": str(exc)})
    return rpc.RpcError(rpc.TRANSPORT_ERROR, data={"detail": f"{type(exc).__name__}: {exc}"})


# --- parameter validation (types and `ch` only; value ranges belong to the builders) --------

def _bad(field: str, why: str) -> rpc.RpcError:
    return rpc.RpcError(rpc.INVALID_PARAMS, data={"field": field, "detail": why})


def p_int(params: Params, name: str, lo: int | None = None, hi: int | None = None,
          default: int | None = None) -> int:
    if name not in params:
        if default is not None:
            return default
        raise _bad(name, "missing")
    v = params[name]
    if isinstance(v, bool) or not isinstance(v, int):
        raise _bad(name, "must be an integer")
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise _bad(name, f"must be {lo}..{hi}")
    return v


def p_num(params: Params, name: str) -> float:
    if name not in params:
        raise _bad(name, "missing")
    v = params[name]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise _bad(name, "must be a number")
    return float(v)


def p_bool(params: Params, name: str, default: bool | None = None) -> bool:
    if name not in params:
        if default is not None:
            return default
        raise _bad(name, "missing")
    if not isinstance(params[name], bool):
        raise _bad(name, "must be a boolean")
    return bool(params[name])


def p_enum(params: Params, name: str, allowed: tuple[str, ...]) -> str:
    v = params.get(name)
    if not isinstance(v, str) or v not in allowed:
        raise _bad(name, f"must be one of {', '.join(allowed)}")
    return v


def p_ch(params: Params) -> int:
    return p_int(params, "ch", 1, 10)


def _hex(pkt: bytes | bytearray) -> str:
    return bytes(pkt).hex()


class EngineCore:
    """Dispatches requests and owns the connection state (data-model.md state machine).

    Engine-local methods are answered on the caller's thread and never wait for the amp; every
    device method becomes a job in a priority scheduler served by one worker thread (the amp is
    half-duplex). Replies therefore may come out of request order (api_version 2).
    """

    def __init__(
        self,
        writer: rpc.MessageWriter | None = None,
        transport_factory: TransportFactory = default_factory,
        poll_interval_s: float | None = None,
        clock: SimClock | None = None,
        threaded: bool = True,
        link_sim: LinkProfile | None = None,
        ble_sim_scan: BleSimScan | None = None,
    ) -> None:
        self.link_sim = link_sim
        self.ble_sim_scan = ble_sim_scan or BleSimScan()
        self._poll_interval = poll_interval_s
        self._poller: Poller | None = None
        self.writer = writer
        self.stop_requested = False
        self._factory = transport_factory
        self._clock: SimClock = clock or RealClock()
        self._threaded = threaded
        self._lock = threading.RLock()
        self._hlock = threading.Lock()  # guards self._health
        self._state = "disconnected"
        self._transport: Transport | None = None
        self._kind: str | None = None
        self._index = 0
        self._device_count: int | None = None
        self._firmware: str | None = None
        self._source_hint = 0
        self._reconnects = 0
        self._had_link = False
        self._health: LinkHealth | None = None
        self._last_level: str | None = None
        self._last_link_emit = -1e9
        self.link_log = LinkLog()
        self._last_connect_failure = ""
        self.conn_events = ConnectionEvents(self.link_log.add)
        self._sim_amp: Any = None  # ble-sim amp state: survives reconnects like a real amp
        self.sched = Scheduler()
        self._worker: threading.Thread | None = None
        self._ticker: threading.Thread | None = None
        self._ticker_stop = threading.Event()
        self._closing = False
        self.topics: set[str] = set()
        self._methods: dict[str, Callable[[Params], Any]] = {
            "engine.hello": self.hello,
            "engine.shutdown": self.shutdown,
            "device.connect": self.connect,
            "device.disconnect": self.disconnect,
            "device.list": self.device_list,
            "device.status": self.status,
            "link.stats": self.link_stats,
            "link.log": self.link_log_method,
            "requests.cancel": self.requests_cancel,
            "settings.get": self.settings_get,
            "settings.set": self.settings_set,
            "ble.scan": self.ble_scan,
            "channel.read": self.channel_read,
            "master.read": self.master_read,
            "eq.set_band": self.eq_set_band,
            "eq.set_bypass": self.eq_set_bypass,
            "eq.reset": self.eq_reset,
            "channel.set_gain": self.channel_set_gain,
            "channel.set_mute": self.channel_set_mute,
            "channel.set_phase": self.channel_set_phase,
            "xover.set_hpf": self.xover_set_hpf,
            "xover.set_lpf": self.xover_set_lpf,
            "master.set_volume": self.master_set_volume,
            "events.subscribe": self.events_subscribe,
            "channel.read_all": self.channel_read_all,
            "channel.set_delay": self.channel_set_delay,
            "channel.set_speaker_type": self.channel_set_speaker_type,
            "channel.solo": self.channel_solo,
            "master.set_mute": self.master_set_mute,
            "source.set_low": self.source_set_low,
            "source.set_high": self.source_set_high,
            "link.set": self.link_set,
            "channel.set_gains": self.channel_set_gains,
            "delay.set_unit": self.delay_set_unit,
            # feature 003 (dialogs)
            "routing.set": self.routing_set,
            "bridge.set": self.bridge_set,
            "preset.save": self.preset_save,
            "preset.recall": self.preset_recall,
            "preset.export": self.preset_export,
            "preset.import": self.preset_import,
            "sensitivity.set": self.sensitivity_set,
            "noise_gate.measure": self.noise_gate_measure,
            "noise_gate.set_threshold": self.noise_gate_set_threshold,
            "noise_gate.set_enabled": self.noise_gate_set_enabled,
        }

    # --- dispatch -----------------------------------------------------------------------

    def _priority(self, method: str, params: Params) -> int:
        if method == "master.read":
            return P1
        if method == "channel.read":
            return P2 if params.get("priority") == "bulk" else P1
        return P0

    def dispatch(self, req_id: int | None, method: str, params: Params, done: ReplyFn) -> None:
        """Run `method`; `done(result, error)` is called exactly once (any thread)."""
        fn = self._methods.get(method)
        if fn is None:
            done(None, rpc.RpcError(rpc.METHOD_NOT_FOUND, data={"method": method}))
            return
        if method in LOCAL_METHODS:
            try:
                result = fn(params)
            except Exception as exc:
                done(None, map_exception(exc))
            else:
                done(result, None)
            return
        if method == "ble.scan":
            def run() -> None:
                try:
                    result = fn(params)
                except Exception as exc:
                    done(None, map_exception(exc))
                else:
                    done(result, None)

            threading.Thread(target=run, daemon=True, name="octapro-ble-scan").start()
            return
        if method == "channel.read_all":
            self._dispatch_read_all(params, done)
            return

        def finish(result: Any, exc: Exception | None) -> None:
            if exc is None:
                done(result, None)
            else:
                done(None, map_exception(exc))

        self._submit(Job(fn=lambda: fn(params), done=finish,
                         priority=self._priority(method, params), req_id=req_id))

    def _submit(self, job: Job) -> None:
        self.sched.submit(job)
        if self._threaded:
            self._ensure_worker()

    def _dispatch_read_all(self, params: Params, done: ReplyFn) -> None:
        """One P2 job per channel so writes interleave; one reply when all ten are in."""
        results: list[Any] = [None] * 10
        state = {"left": 10, "failed": False}
        lock = threading.Lock()

        def make(ch: int) -> Job:
            def fn() -> Any:
                if state["failed"]:
                    return None
                block = parse_channel_block(self._read_block(ch), ch, warn=warn_unknown)
                return serialize.channel_state(block, ch)

            def finish(result: Any, exc: Exception | None) -> None:
                with lock:
                    if state["failed"]:
                        return
                    if exc is not None:
                        state["failed"] = True
                    else:
                        results[ch - 1] = result
                        state["left"] -= 1
                    ok = state["left"] == 0
                if exc is not None:
                    done(None, map_exception(exc))
                elif ok:
                    done({"channels": results}, None)

            return Job(fn=fn, done=finish, priority=P2)

        for ch in range(1, 11):
            self._submit(make(ch))

    def call(self, method: str, params: Params) -> Any:
        """Synchronous convenience (tests, CLI-style use): dispatch and wait for the result."""
        box: list[tuple[Any, rpc.RpcError | None]] = []
        ev = threading.Event()

        def done(result: Any, err: rpc.RpcError | None) -> None:
            box.append((result, err))
            ev.set()

        self.dispatch(None, method, params, done)
        if method == "ble.scan" or (self._threaded and method not in LOCAL_METHODS):
            ev.wait()
        else:
            self.run_pending()
            ev.wait(0)
        if not box:
            raise rpc.RpcError(rpc.TRANSPORT_ERROR, data={"detail": "request did not complete"})
        result, err = box[0]
        if err is not None:
            raise err
        return result

    def run_pending(self) -> int:
        """Inline mode: run queued jobs (and a due heartbeat) until nothing is left."""
        n = 0
        while self.sched.step(self._clock.now()):
            n += 1
        return n

    def drain(self, timeout: float = 60.0) -> None:
        """Wait until every queued request has been answered (end of input)."""
        if not self._threaded:
            self.run_pending()
            return
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.sched.depth == 0 and self.sched.in_flight is None:
                return
            time.sleep(0.005)

    def _ensure_worker(self) -> None:
        if self._worker is None and not self._closing:
            self._worker = threading.Thread(target=self._worker_loop, daemon=True,
                                            name="octapro-device-worker")
            self._worker.start()

    def _worker_loop(self) -> None:
        while not self._closing:
            now = self._clock.now()
            if self.sched.step(now):
                continue
            wake = self.sched.next_wakeup(now)
            self.sched.wait(1.0 if wake is None else min(1.0, max(wake, 0.001)))

    def close(self) -> None:
        """Release the device (also on engine exit)."""
        self._closing = True
        self._stop_ticker()
        self.sched.clear_heartbeat()
        self.sched.fail_all(lambda: rpc.RpcError(rpc.NOT_CONNECTED))
        with self._lock:
            self._drop_transport()
            self._state = "disconnected"

    # --- events -------------------------------------------------------------------------

    def emit(self, method: str, params: Params) -> None:
        if self.writer is not None:
            self.writer.send_event(method, params)

    def _emit_connection(self, state: str, reason: str | None = None) -> None:
        params: Params = {"state": state, "transport": self._kind}
        if reason:
            params["reason"] = reason
        self.link_log.add(f"connection {state}" + (f" ({reason})" if reason else ""))
        self.emit("event.connection", params)

    # --- engine.* -----------------------------------------------------------------------

    def hello(self, params: Params) -> Params:
        return {
            "api_version": API_VERSION,
            "engine_version": __version__,
            "methods": sorted(self._methods),
            "transports": list(TRANSPORT_KINDS),
            "ble": ble_availability(),
            "usb": usbbackend.describe(),
            "link_sim": str(self.link_sim) if self.link_sim is not None else None,
            "platform": "linux" if sys.platform.startswith("linux") else sys.platform,
        }

    def shutdown(self, params: Params) -> Params:
        self.stop_requested = True
        self.close()
        return {}

    # --- device.* -----------------------------------------------------------------------

    def device_list(self, params: Params) -> Params:
        """Count the amplifiers a transport kind can see, without opening or claiming one."""
        kind = p_enum(params, "transport", ("usb", "hid", "fake"))
        if kind == "fake":
            return {"count": 1}
        if kind == "hid":
            from octapro.transport import oshid

            return {"count": len(oshid.default_backend().enumerate())}
        from octapro.protocol.constants import PID, VID

        try:
            import usb.core as _core
        except ImportError as exc:
            raise UsbLibraryMissing(f"pyusb is not available: {exc}") from exc
        try:
            found = list(_core.find(find_all=True, idVendor=VID, idProduct=PID,
                                    backend=usbbackend.get_backend()))
        except _core.NoBackendError as exc:
            raise UsbLibraryMissing(f"no libusb library could be loaded: {exc}") from exc
        return {"count": len(found)}

    def _connected_result(self) -> Params:
        t = self._transport
        res: Params = {"state": "connected", "transport": self._kind, "firmware": self._firmware,
                       "device_count": self._device_count}
        if self._kind in BLE_KINDS:
            res["address"] = getattr(t, "address", None)
            res["mtu"] = getattr(t, "mtu", None)
        return res

    def _make_transport(self, kind: str, index: int, address: str | None) -> Any:
        """Construct (not open) the transport; wraps it in the link simulator when one is set."""
        sim = self.link_sim
        if sim is not None and kind not in SIM_ALLOWED_KINDS:
            raise rpc.RpcError(rpc.FORBIDDEN, data={
                "detail": "link simulation is only allowed with fake, hid and ble-sim"})
        if kind == "ble-sim":
            self.ble_sim_scan.check_connect()
            transport: Any = BleSimTransport(sim, self._clock, state=self._sim_amp)
            self._sim_amp = transport.state
        elif kind == "ble":
            from octapro.transport.ble import BleTransport

            cfg = config.load_config()
            transport = BleTransport(address=address or cfg.ble.address, name=cfg.ble.name,
                                     clock=self._clock)
        else:
            transport = self._factory(kind, index)
        if sim is not None:
            transport = LatencyTransport(transport, sim, self._clock)
        return transport

    def _log_connect_failure(self, kind: str, exc: Exception) -> None:
        """Full detail for the dialog's Copy log (the status box only has room for a few words);
        the 2 s retry loop repeats the same failure, so only a changed message is logged."""
        line = f"connect failed ({kind}): {type(exc).__name__}: {exc}"
        if line != self._last_connect_failure:
            self._last_connect_failure = line
            self.link_log.add(line)

    def connect(self, params: Params) -> Params:
        kind = params.get("transport")
        if not isinstance(kind, str):
            raise _bad("transport", "missing")
        if kind not in TRANSPORT_KINDS:
            raise _bad("transport", f"must be one of {', '.join(TRANSPORT_KINDS)}")
        index = p_int(params, "device_index", 0, None, default=0)
        address = params.get("address")
        if address is not None and not isinstance(address, str):
            raise _bad("address", "must be a string")
        with self._lock:
            if self._state != "disconnected":
                if (kind, index) == (self._kind, self._index) and self._state == "connected":
                    return self._connected_result()
                raise rpc.RpcError(rpc.BUSY, data={"state": self._state, "transport": self._kind})
            if self.link_sim is not None and kind not in SIM_ALLOWED_KINDS:
                raise rpc.RpcError(rpc.FORBIDDEN, data={
                    "detail": "link simulation is only allowed with fake, hid and ble-sim"})
            self._state, self._kind, self._index = "connecting", kind, index
        self._emit_connection("connecting")
        try:  # no lock held: a slow open (BLE) must not block device.status
            transport = self._make_transport(kind, index, address)
            transport.open()
            self.link_log.add("session open")
        except Exception as exc:
            with self._lock:
                self._state = "disconnected"
            self._log_connect_failure(kind, exc)
            self.conn_events.attempt_failed(type(exc).__name__)
            self._emit_connection("disconnected", reason=type(exc).__name__)
            raise
        now = self._clock.now()
        health = LinkHealth(kind, simulated=bool(getattr(transport, "simulated", False)), now=now)
        with self._lock:
            self._transport = transport
            self._device_count = getattr(transport, "device_count", None)
            self._state = "connected"  # _xact requires it for the banner read
        with self._hlock:
            self._health = health
        self._last_level = None
        self._install_hooks(transport, health)
        self._start_heartbeat(transport, kind)
        self._firmware = self._read_firmware()
        if self._had_link:
            self._reconnects += 1
        self._had_link = True
        self.conn_events.connected(self._clock.now())
        self._emit_connection("connected")
        self._start_ticker()
        return self._connected_result()

    def _install_hooks(self, transport: Any, health: LinkHealth) -> None:
        if health.adaptive and hasattr(transport, "timeout_provider"):
            transport.timeout_provider = lambda pkt: health.timeout_s(class_of_request(pkt))
        if hasattr(transport, "on_lost"):
            transport.on_lost = lambda reason: self._lost(reason, from_callback=True)
        if hasattr(transport, "event_sink"):
            transport.event_sink = self.link_log.add

    def _read_firmware(self) -> str | None:
        try:
            fw = self._read_master().firmware
        except Exception as exc:  # the connection works even if the banner read fails
            warn_unknown("engine_firmware_read", repr(exc), "device.connect")
            return None
        return fw or None

    def disconnect(self, params: Params) -> Params:
        self._stop_ticker()
        self.sched.clear_heartbeat()
        self.sched.fail_all(lambda: rpc.RpcError(rpc.NOT_CONNECTED))
        with self._lock:
            was = self._state
            self._drop_transport()
            self._state = "disconnected"
        if was != "disconnected":
            self._note_down("requested")
            self._emit_connection("disconnected", reason="requested")
        return {"state": "disconnected"}

    def _drop_transport(self) -> None:
        self._poller = None
        t = self._transport
        self._transport = None
        if t is not None:
            try:
                t.close()  # type: ignore[attr-defined]
            except Exception as exc:
                warn_unknown("engine_close", repr(exc), "closing transport")

    def status(self, params: Params) -> Params:
        with self._lock:
            return {"state": self._state, "transport": self._kind if self._state != "disconnected"
                    else None, "api_version": API_VERSION, "device_count": self._device_count}

    # --- heartbeat (the engine never calls start_keepalive) -----------------------------------

    def _start_heartbeat(self, transport: Any, kind: str) -> None:
        mode = "master" if kind in BLE_KINDS else "keepalive"
        self._poller = Poller(self._xact, self.emit, lambda: set(self.topics), mode,
                              lambda: self._source_hint)
        poller = self._poller

        def interval() -> float:
            if self._poll_interval is not None:
                return self._poll_interval
            h = self._health
            return h.heartbeat_interval_s() if h is not None else 0.45

        self.sched.set_heartbeat(poller.tick, interval, self._clock.now())

    def _lost(self, reason: str, from_callback: bool = False) -> None:
        """The link is gone (health rule, or the transport's own disconnect callback)."""
        with self._lock:
            if self._state != "connected":
                return
            self._state = "disconnected"
            t, self._transport = self._transport, None
        self._poller = None
        self.sched.clear_heartbeat()
        self.sched.fail_all(lambda: rpc.RpcError(rpc.NOT_CONNECTED))
        self._ticker_stop.set()
        self._note_down(reason)
        self._emit_connection("disconnected", reason=reason)
        if t is not None:
            def shut() -> None:
                try:
                    t.close()  # type: ignore[attr-defined]
                except Exception as exc:
                    warn_unknown("engine_close", repr(exc), "closing lost transport")

            if from_callback:  # the callback runs on the transport's own loop thread
                threading.Thread(target=shut, daemon=True, name="octapro-close").start()
            else:
                shut()

    def _note_down(self, reason: str) -> None:
        h = self._health
        self.conn_events.disconnected(self._clock.now(), reason,
                                      None if h is None else h.last_rtt_ms)

    # --- link statistics ------------------------------------------------------------------

    def _link_stats(self, now: float) -> Params:
        with self._hlock:
            health = self._health
            if health is None:
                raise rpc.RpcError(rpc.NOT_CONNECTED)
            t = self._transport
            mtu = getattr(t, "mtu", None)
            stats = health.stats(
                now,
                queue_depth=self.sched.depth,
                stale_frames=int(getattr(t, "stale_frames", 0) or 0),
                reconnects=self._reconnects,
                mtu=mtu if isinstance(mtu, int) else None,
            )
            stats["conn"] = self.conn_events.snapshot(now)
            return stats

    def link_stats(self, params: Params) -> Params:
        return self._link_stats(self._clock.now())

    def link_log_method(self, params: Params) -> Params:
        n = p_int(params, "max_lines", 1, 300, default=300)
        return {"lines": self.link_log.lines(n),
                "summary": self.conn_events.summary_lines(self._clock.now())}

    def requests_cancel(self, params: Params) -> Params:
        ids = params.get("ids")
        if not isinstance(ids, list) or not all(
                isinstance(i, int) and not isinstance(i, bool) for i in ids):
            raise _bad("ids", "must be a list of request ids")
        return {"cancelled": self.sched.cancel(ids)}

    # --- settings and discovery (engine-local) ----------------------------------------------

    @staticmethod
    def _settings_view(cfg: config.Config) -> Params:
        return {"transport": cfg.app.transport,
                "ble": {"address": cfg.ble.address, "name": cfg.ble.name}}

    def settings_get(self, params: Params) -> Params:
        return self._settings_view(config.load_config())

    def settings_set(self, params: Params) -> Params:
        cfg = config.load_config()
        unknown = set(params) - {"transport", "ble"}
        if unknown:
            raise _bad(sorted(unknown)[0], "unknown setting")
        if "transport" in params:
            if params["transport"] not in ("usb", "ble"):
                raise _bad("transport", "must be usb or ble")
            cfg.app.transport = params["transport"]
        if "ble" in params:
            ble = params["ble"]
            if not isinstance(ble, dict) or set(ble) - {"address", "name"}:
                raise _bad("ble", "must be an object with address and/or name")
            if "address" in ble:
                if ble["address"] is not None and not isinstance(ble["address"], str):
                    raise _bad("ble.address", "must be a string or null")
                cfg.ble.address = ble["address"]
            if "name" in ble:
                if not isinstance(ble["name"], str) or not ble["name"]:
                    raise _bad("ble.name", "must be a non-empty string")
                cfg.ble.name = ble["name"]
        try:
            config.save_config(cfg)
        except OSError as exc:
            raise rpc.RpcError(rpc.FILE_ERROR, data={"message": f"cannot save settings: {exc}"}
                               ) from exc
        return self._settings_view(cfg)

    def ble_scan(self, params: Params) -> Params:
        """List nearby BLE devices (runs on its own thread; `transport: "ble-sim"` lists the
        simulated peripherals)."""
        seconds = p_int(params, "seconds", 1, 30, default=6)
        kind = params.get("transport", "ble")
        if kind not in ("ble", "ble-sim"):
            raise _bad("transport", "must be ble or ble-sim")
        with self._lock:
            if self._state in ("connected", "connecting") and self._kind in BLE_KINDS:
                raise rpc.RpcError(rpc.BUSY, data={"state": self._state,
                                                   "transport": self._kind})
        if kind == "ble-sim":
            if self.ble_sim_scan.prompt_ms:
                self._clock.sleep(self.ble_sim_scan.prompt_ms / 1000.0)
            return {"devices": sort_scan(self.ble_sim_scan.devices())}
        return {"devices": sort_scan(self._scan_real(seconds))}

    def _scan_real(self, seconds: int) -> list[Params]:
        import asyncio

        from octapro.transport.ble import _import_bleak, map_bleak_error

        bleak = _import_bleak()

        async def scan() -> Any:
            return await bleak.BleakScanner.discover(timeout=seconds, return_adv=True)

        try:
            found = asyncio.run(scan())
        except Exception as exc:
            raise map_bleak_error(exc) from exc
        out: list[Params] = []
        for dev, adv in found.values():
            name = getattr(dev, "name", None) or getattr(adv, "local_name", None) or ""
            rssi = getattr(adv, "rssi", None)
            out.append({"address": dev.address, "name": name,
                        "rssi": rssi if isinstance(rssi, int) else None,
                        "is_octapro": _is_octapro(name)})
        return out

    def link_tick(self, now: float | None = None) -> None:
        """Emit `event.link` on a level change and at most once per second while connected."""
        now = self._clock.now() if now is None else now
        with self._lock:
            if self._state != "connected":
                return
        try:
            stats = self._link_stats(now)
        except rpc.RpcError:
            return
        changed = stats["level"] != self._last_level
        if changed or now - self._last_link_emit >= 1.0:
            self._last_level = stats["level"]
            self._last_link_emit = now
            if "link" in self.topics:
                self.emit("event.link", stats)

    def _start_ticker(self) -> None:
        if not self._threaded:
            return
        self._ticker_stop = threading.Event()
        stop = self._ticker_stop

        def loop() -> None:
            while not stop.wait(0.5):
                self.link_tick()

        self._ticker = threading.Thread(target=loop, daemon=True, name="octapro-link-tick")
        self._ticker.start()

    def _stop_ticker(self) -> None:
        self._ticker_stop.set()
        self._ticker = None

    # --- device access ------------------------------------------------------------------

    def _xact(self, pkt: bytes | bytearray) -> bytes:
        with self._lock:
            t = self._transport
            if self._state != "connected" or t is None:
                raise rpc.RpcError(rpc.NOT_CONNECTED)
        data = bytes(pkt)
        health = self._health
        assert health is not None
        cls = class_of_request(data)
        start = self._clock.now()
        with self._hlock:
            health.begin(start, cls)
        self.link_log.add("> " + data[: int.from_bytes(data[2:4], "little") + 4].hex())
        try:
            resp = t.transact(data)
        except LinkLost:
            with self._hlock:
                health.abort()
            self._lost("lost")
            raise rpc.RpcError(rpc.NOT_CONNECTED) from None
        except TransportTimeout as exc:
            end = self._clock.now()
            with self._hlock:
                health.end(end, ok=False)
                reason = health.lost(end)
            self.link_log.add(f"timeout after {(end - start) * 1000:.0f} ms: {exc}")
            if reason is not None:
                self._lost(reason)
            raise
        except Exception:
            with self._hlock:
                health.abort()
            raise
        end = self._clock.now()
        with self._hlock:
            health.end(end, ok=True)
        self.sched.note_traffic(end)
        self.link_log.add(f"< {resp[2:18].hex()}… ({(end - start) * 1000:.0f} ms)")
        return resp

    def _read_block(self, ch: int) -> bytes:
        resp = self._xact(P.build_read_channel(ch))
        ip = P.InPacket(resp)
        if ip.is_ack_short:
            raise rpc.RpcError(rpc.TRANSPORT_ERROR,
                               data={"detail": "device refused READ_BLOCK (session not open?)"})
        data = ip.data[: ip.data_len]
        if ip.data_len - 2 <= len(data) < ip.data_len:
            # BLE drops the 2 trailing zero bytes of a block (docs/findings/BLE.md); restore them
            # so the block parsers see the same length as over USB
            data += bytes(ip.data_len - len(data))
        return data

    def _read_master(self) -> Any:
        return parse_master_block(self._read_block(0), warn=warn_unknown)

    # --- reads --------------------------------------------------------------------------

    def channel_read(self, params: Params) -> Params:
        ch = p_ch(params)
        include_raw = p_bool(params, "include_raw", False)
        block = parse_channel_block(self._read_block(ch), ch, warn=warn_unknown)
        return serialize.channel_state(block, ch, include_raw)

    def master_read(self, params: Params) -> Params:
        return serialize.master_state(self._read_master())

    # --- writes -------------------------------------------------------------------------

    def _write(self, params: Params, pkt: bytes | bytearray, applied: Params) -> Params:
        dry = p_bool(params, "dry_run", False)
        if not dry:
            self._xact(pkt)
        return {"sent": not dry, "applied": applied, "packet_hex": _hex(pkt)}

    def eq_set_band(self, params: Params) -> Params:
        ch, band = p_ch(params), p_int(params, "band")
        freq, gain, q = p_num(params, "freq_hz"), p_num(params, "gain_db"), p_num(params, "q")
        p_bool(params, "dry_run", False)
        pkt = P.build_eq_band(ch, band, gain_db=gain, freq_hz=freq, q=q)
        applied = {"ch": ch, "band": band, "freq_hz": round(serialize.f32(pkt), 2),
                   "gain_db": round((pkt[11] - 0x78) / 10.0, 1), "q": round(pkt[12] / 10.0, 1)}
        return self._write(params, pkt, applied)

    def eq_set_bypass(self, params: Params) -> Params:
        ch, on = p_ch(params), p_bool(params, "on")
        return self._write(params, P.build_eq_pass(ch, on), {"ch": ch, "on": on})

    def eq_reset(self, params: Params) -> Params:
        has_all = "all" in params
        if has_all == ("ch" in params):  # both or neither
            raise _bad("ch", "give either ch or all: true")
        if has_all:
            if params["all"] is not True:
                raise _bad("all", "must be true")
            return self._write(params, P.build_eq_reset(EQ_RESET_ALL), {"all": True})
        ch = p_ch(params)
        return self._write(params, P.build_eq_reset(ch), {"ch": ch})

    def channel_set_gain(self, params: Params) -> Params:
        ch, db = p_ch(params), p_num(params, "db")
        pkt = P.build_channel_gain(ch, db)
        return self._write(params, pkt, {"ch": ch, "db": round(serialize.f32(pkt), 3)})

    def channel_set_mute(self, params: Params) -> Params:
        ch, on = p_ch(params), p_bool(params, "on")
        return self._write(params, P.build_mute(ch, on), {"ch": ch, "on": on})

    def channel_set_phase(self, params: Params) -> Params:
        ch, inv = p_ch(params), p_bool(params, "inverted")
        return self._write(params, P.build_phase(ch, inv), {"ch": ch, "inverted": inv})

    def _xover(self, params: Params, build: Callable[..., bytearray]) -> Params:
        ch, freq = p_ch(params), p_num(params, "freq_hz")
        slope = p_int(params, "slope_db_oct")
        tname = params.get("type")
        if not isinstance(tname, str) or tname not in _TYPE_CODES:
            raise _bad("type", "must be lr, bessel or butterworth")
        pkt = build(ch, freq, slope, _TYPE_CODES[tname])
        applied = {"ch": ch, "freq_hz": round(serialize.f32(pkt), 2),
                   "slope_db_oct": (pkt[11] + 1) * 6, "type": tname}
        return self._write(params, pkt, applied)

    def xover_set_hpf(self, params: Params) -> Params:
        return self._xover(params, P.build_hpf)

    def xover_set_lpf(self, params: Params) -> Params:
        return self._xover(params, P.build_lpf)

    def master_set_volume(self, params: Params) -> Params:
        db = p_num(params, "db")
        pkt = P.build_write_master_volume(db)
        return self._write(params, pkt, {"db": round(serialize.f32(pkt), 3)})

    # --- feature 002: main mixer window ----------------------------------------------------

    def channel_read_all(self, params: Params) -> Params:
        """Synchronous form (used by `dispatch` as ten P2 jobs; kept for direct callers)."""
        states = []
        for ch in range(1, 11):
            block = parse_channel_block(self._read_block(ch), ch, warn=warn_unknown)
            states.append(serialize.channel_state(block, ch))
        return {"channels": states}

    def channel_set_delay(self, params: Params) -> Params:
        ch, ms = p_ch(params), p_num(params, "ms")
        pkt = P.build_channel_delay(ch, ms)
        return self._write(params, pkt, {"ch": ch, "ms": round(serialize.f32(pkt), 4)})

    def channel_set_speaker_type(self, params: Params) -> Params:
        ch = p_ch(params)
        name = p_enum(params, "type", serialize.SPEAKER_TYPES)
        code = speaker_type_code(name)
        return self._write(params, P.build_speaker_type(ch, code),
                           {"ch": ch, "type": name, "code": code})

    def channel_solo(self, params: Params) -> Params:
        from octapro.commands.write import solo_packets

        ch, on = p_ch(params), p_bool(params, "on")
        dry = p_bool(params, "dry_run", False)
        packets = solo_packets(ch, on)
        sent = 0
        try:
            if not dry:
                for _, pkt in packets:
                    self._xact(pkt)
                    sent += 1
        except Exception as exc:
            err = map_exception(exc)
            data = dict(err.data) if isinstance(err.data, dict) else {}
            data["sent_count"] = sent
            raise rpc.RpcError(err.code, data=data) from exc
        hexes = [p.hex() for _, p in packets]
        return {"sent": not dry, "packet_hex": hexes[-1], "packets_hex": hexes,
                "applied": {"ch": ch, "on": on, "muted_channels": [c for c, _ in packets] if on
                            else []}}

    def master_set_mute(self, params: Params) -> Params:
        on = p_bool(params, "on")
        return self._write(params, P.build_mute(0, on), {"on": on})

    def source_set_low(self, params: Params) -> Params:
        name = p_enum(params, "source", tuple(serialize.LOW_SOURCES))
        code = serialize.LOW_SOURCES[name]
        self._source_hint = code
        return self._write(params, P.build_source_low(code), {"source": name, "code": code})

    def source_set_high(self, params: Params) -> Params:
        name = p_enum(params, "source", tuple(serialize.HIGH_SOURCES))
        code = serialize.HIGH_SOURCES[name]
        return self._write(params, P.build_source_high(code), {"source": name, "code": code})

    def link_set(self, params: Params) -> Params:
        groups = params.get("groups")
        if not isinstance(groups, list) or not all(
                isinstance(g, list) and all(isinstance(c, int) and not isinstance(c, bool)
                                            for c in g) for g in groups):
            raise _bad("groups", "must be a list of lists of channel numbers")
        leaders = params.get("leaders")
        if leaders is not None and (not isinstance(leaders, list) or not all(
                isinstance(c, int) and not isinstance(c, bool) for c in leaders)):
            raise _bad("leaders", "must be a list of channel numbers, one per group")
        norm = [sorted(set(g)) for g in groups]
        if leaders is not None and len(leaders) != len(norm):
            raise rpc.RpcError(rpc.OUT_OF_RANGE,
                               data={"message": "leaders needs one channel per group"})
        pkt = P.build_link(norm, leaders) if norm else P.build_link_reset()
        applied: Params = {"groups": norm if leaders is not None else sorted(norm)}
        if leaders is not None and norm:
            applied["leaders"] = list(leaders)
        return self._write(params, pkt, applied)

    def channel_set_gains(self, params: Params) -> Params:
        """CMD 0x2c: all ten channel gains in one packet (additive, api_version stays 1)."""
        gains = params.get("gains_db")
        if (not isinstance(gains, list) or len(gains) != 10 or not all(
                isinstance(g, (int, float)) and not isinstance(g, bool) for g in gains)):
            raise _bad("gains_db", "must be a list of 10 numbers")
        pkt = P.build_gain_vector([float(g) for g in gains])
        applied = {"gains_db": [round(serialize.f32(pkt, 7 + 4 * i), 3) for i in range(10)]}
        return self._write(params, pkt, applied)

    def delay_set_unit(self, params: Params) -> Params:
        name = p_enum(params, "unit", tuple(serialize.DELAY_UNITS))
        code = serialize.DELAY_UNITS[name]
        return self._write(params, P.build_delay_unit(code), {"unit": name, "code": code})

    # --- feature 003: dialogs ------------------------------------------------------------------

    def _send_all(self, params: Params, packets: list[bytes | bytearray],
                  applied: Params, progress_op: str | None = None) -> Params:
        """Send packets in order; a failure reports how many went out (`data.sent_count`)."""
        dry = p_bool(params, "dry_run", False)
        sent = 0
        total = len(packets)
        try:
            if not dry:
                for pkt in packets:
                    self._xact(pkt)
                    sent += 1
                    if progress_op and "progress" in self.topics and (
                            sent % 10 == 0 or sent == total):
                        self.emit("event.progress",
                                  {"op": progress_op, "done": sent, "total": total})
        except Exception as exc:
            err = map_exception(exc)
            data = dict(err.data) if isinstance(err.data, dict) else {}
            data["sent_count"] = sent
            raise rpc.RpcError(err.code, data=data) from exc
        hexes = [_hex(p) for p in packets]
        return {"sent": not dry, "applied": applied, "packet_hex": hexes[-1],
                "packets_hex": hexes}

    def routing_set(self, params: Params) -> Params:
        ch = p_ch(params)
        changes = params.get("changes")
        if not isinstance(changes, dict):
            raise _bad("changes", "must be an object of crosspoint -> percent")
        p_bool(params, "dry_run", False)
        if not changes:
            raise rpc.RpcError(rpc.OUT_OF_RANGE, data={"message": "changes is empty"})
        clean: dict[str, int] = {}
        for name, lv in changes.items():
            if name not in ROUTING_CROSSPOINTS:
                raise rpc.RpcError(rpc.OUT_OF_RANGE, data={"message": f"unknown input {name!r}"})
            if isinstance(lv, bool) or not isinstance(lv, int) or not 0 <= lv <= 100:
                raise rpc.RpcError(rpc.OUT_OF_RANGE,
                                   data={"message": f"{name} level must be an integer 0..100"})
            clean[name] = lv
        row = P.routing_row_from_block(self._read_block(ch))  # read-modify-write, like the app
        pkt = P.build_routing_row(ch, row, clean)
        new_row = bytes(pkt[6:35])
        applied = {"ch": ch, "changes": clean, **serialize.routing_state(new_row)}
        return self._write(params, pkt, applied)

    def bridge_set(self, params: Params) -> Params:
        on = p_bool(params, "on")
        res = self._send_all(params, [P.build_link_reset(), P.build_bridge(on)], {"on": on})
        return res

    def preset_save(self, params: Params) -> Params:
        slot = p_int(params, "slot")
        return self._write(params, P.build_preset_save(slot), {"slot": slot})

    def preset_recall(self, params: Params) -> Params:
        slot = p_int(params, "slot")
        return self._send_all(params, [P.build_preset_recall(slot), P.build_link_reset()],
                              {"slot": slot})

    def sensitivity_set(self, params: Params) -> Params:
        level = p_enum(params, "level", tuple(serialize.SENSITIVITY))
        code = serialize.SENSITIVITY[level]
        return self._write(params, P.build_sensitivity(code), {"level": level, "code": code})

    def noise_gate_measure(self, params: Params) -> Params:
        res = self._write(params, P.build_noise_gate_get(), {})
        res["threshold_db"] = (None if not res["sent"]
                               else round(self._read_master().noise_gate_db, 3))
        return res

    def noise_gate_set_threshold(self, params: Params) -> Params:
        db = p_num(params, "db")
        lo, hi = NOISE_GATE_RANGE_DB
        if not lo <= db <= hi:
            raise rpc.RpcError(rpc.OUT_OF_RANGE,
                               data={"message": f"noise gate threshold must be {lo}..{hi} dB"})
        return self._write(params, P.build_noise_gate_set(db), {"db": db})

    def noise_gate_set_enabled(self, params: Params) -> Params:
        on = p_bool(params, "on")
        return self._write(params, P.build_noise_gate_onoff(on), {"on": on})

    @staticmethod
    def _file_error(message: str) -> rpc.RpcError:
        return rpc.RpcError(rpc.FILE_ERROR, data={"message": message})

    def preset_export(self, params: Params) -> Params:
        from octapro.commands.preset_io import channel_payload_to_dat_block, serialize_dat

        path = params.get("path")
        if not isinstance(path, str) or not Path(path).is_absolute():
            raise self._file_error("path must be an absolute file path")
        if not Path(path).parent.is_dir():
            raise self._file_error(f"folder does not exist: {Path(path).parent}")
        blocks = [channel_payload_to_dat_block(self._read_block(ch)) for ch in range(1, 11)]
        data = serialize_dat(blocks)  # the file is written only after all ten reads worked
        try:
            Path(path).write_bytes(data)
        except OSError as exc:
            raise self._file_error(f"cannot write {path}: {exc.strerror or exc}") from exc
        return {"path": path, "bytes": len(data), "channels": 10}

    def preset_import(self, params: Params) -> Params:
        from octapro.commands.preset_io import dat_channel_packets
        from octapro.protocol.dat import parse_dat

        path = params.get("path")
        if not isinstance(path, str):
            raise _bad("path", "missing")
        p_bool(params, "dry_run", False)
        try:
            preset = parse_dat(Path(path), warn=warn_unknown)
        except Exception as exc:  # missing, unreadable, wrong magic, too short
            raise self._file_error(f"{Path(path).name}: {exc}") from exc
        skipped: list[str] = []

        class _Collect(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                skipped.append(record.getMessage())

        handler, log = _Collect(), logging.getLogger("octapro.preset")
        log.addHandler(handler)
        try:
            packets = [pkt for ch in preset.channels for _, pkt in dat_channel_packets(ch)]
        finally:
            log.removeHandler(handler)
        digest = hashlib.sha256(b"".join(packets)).hexdigest()
        res = self._send_all(params, list(packets), {}, progress_op="preset.import")
        return {"sent": res["sent"], "packet_count": len(packets), "digest": digest,
                "channels": [ch.index for ch in preset.channels], "skipped": skipped}

    # --- events.subscribe ---------------------------------------------------------------

    def events_subscribe(self, params: Params) -> Params:
        topics = params.get("topics")
        if (not isinstance(topics, list) or not all(isinstance(t, str) for t in topics)
                or any(t not in TOPICS for t in topics)):
            raise _bad("topics", f"must be a list of {TOPICS}")
        with self._lock:
            self.topics = set(topics)
        self._on_subscribed()
        return {"topics": list(topics)}

    def _on_subscribed(self) -> None:
        p = self._poller
        if p is not None:
            p.reset()
            # emit the current knob state right away: a heartbeat job at the front of the reads
            self._submit(Job(fn=p.tick, done=lambda _r, _e: None, priority=P1))
