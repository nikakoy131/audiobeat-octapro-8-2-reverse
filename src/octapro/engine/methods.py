"""Engine method table (contracts/engine-api.md, api_version 1).

Every write uses the existing builder named in the contract; the engine never builds packets
itself. Writes are sent immediately (no --commit) but the builders still enforce the vendor
app's value ranges, and channel 0 is not addressable by any write except the master volume.
"""

import hashlib
import logging
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from octapro import __version__
from octapro.engine import API_VERSION, rpc, serialize
from octapro.engine.poller import Poller
from octapro.errors import DeviceNotFound, TransportTimeout, UnsupportedTransport
from octapro.logging import warn_unknown
from octapro.protocol import packet as P
from octapro.protocol.channel import parse_channel_block, parse_master_block
from octapro.protocol.constants import EQ_RESET_ALL, ROUTING_CROSSPOINTS, speaker_type_code
from octapro.transport.base import Transport

Params = dict[str, Any]
TransportFactory = Callable[[str, int], Transport]

TOPICS = ("knob", "connection", "progress")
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


def map_exception(exc: Exception) -> rpc.RpcError:
    """Translate a core exception to the engine's error codes."""
    if isinstance(exc, rpc.RpcError):
        return exc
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
    """Dispatches requests and owns the connection state (data-model.md state machine)."""

    def __init__(
        self,
        writer: rpc.MessageWriter | None = None,
        transport_factory: TransportFactory = default_factory,
        poll_interval_s: float | None = None,
    ) -> None:
        self._poll_interval = poll_interval_s
        self._poller: Poller | None = None
        self.writer = writer
        self.stop_requested = False
        self._factory = transport_factory
        self._lock = threading.RLock()
        self._state = "disconnected"
        self._transport: Transport | None = None
        self._kind: str | None = None
        self._index = 0
        self._device_count: int | None = None
        self._firmware: str | None = None
        self.topics: set[str] = set()
        self._methods: dict[str, Callable[[Params], Any]] = {
            "engine.hello": self.hello,
            "engine.shutdown": self.shutdown,
            "device.connect": self.connect,
            "device.disconnect": self.disconnect,
            "device.status": self.status,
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

    def call(self, method: str, params: Params) -> Any:
        fn = self._methods.get(method)
        if fn is None:
            raise rpc.RpcError(rpc.METHOD_NOT_FOUND, data={"method": method})
        try:
            return fn(params)
        except Exception as exc:  # map core exceptions; RpcError passes through
            raise map_exception(exc) from exc

    def close(self) -> None:
        """Release the device (also on engine exit)."""
        self._on_disconnecting()  # stop the poller before taking the lock (it needs it)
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
        self.emit("event.connection", params)

    # --- engine.* -----------------------------------------------------------------------

    def hello(self, params: Params) -> Params:
        return {
            "api_version": API_VERSION,
            "engine_version": __version__,
            "methods": sorted(self._methods),
            "transports": ["usb", "hid", "fake"],
            "platform": "linux" if sys.platform.startswith("linux") else sys.platform,
        }

    def shutdown(self, params: Params) -> Params:
        self.stop_requested = True
        self.close()
        return {}

    # --- device.* -----------------------------------------------------------------------

    def _connected_result(self) -> Params:
        return {"state": "connected", "transport": self._kind, "firmware": self._firmware,
                "device_count": self._device_count}

    def connect(self, params: Params) -> Params:
        kind = params.get("transport")
        if not isinstance(kind, str):
            raise _bad("transport", "missing")
        if kind == "ble":
            raise rpc.RpcError(rpc.UNSUPPORTED_TRANSPORT,
                               data={"detail": "ble is not available in api 1"})
        if kind not in ("usb", "hid", "fake"):
            raise _bad("transport", "must be usb, hid or fake")
        index = p_int(params, "device_index", 0, None, default=0)
        with self._lock:
            if self._state != "disconnected":
                if (kind, index) == (self._kind, self._index) and self._state == "connected":
                    return self._connected_result()
                raise rpc.RpcError(rpc.BUSY, data={"state": self._state, "transport": self._kind})
            self._state, self._kind, self._index = "connecting", kind, index
            self._emit_connection("connecting")
            try:
                transport = self._factory(kind, index)
                transport.open()  # type: ignore[attr-defined]
            except Exception as exc:
                self._state = "disconnected"
                self._emit_connection("disconnected", reason=type(exc).__name__)
                raise
            self._transport = transport
            self._device_count = getattr(transport, "device_count", None)
            self._state = "connected"  # _xact requires it for the banner read
            self._firmware = self._read_firmware()
            self._emit_connection("connected")
            self._on_connected()
            return self._connected_result()

    def _read_firmware(self) -> str | None:
        try:
            fw = self._read_master().firmware
        except Exception as exc:  # the connection works even if the banner read fails
            warn_unknown("engine_firmware_read", repr(exc), "device.connect")
            return None
        return fw or None

    def disconnect(self, params: Params) -> Params:
        self._on_disconnecting()
        with self._lock:
            was = self._state
            self._drop_transport()
            self._state = "disconnected"
            if was != "disconnected":
                self._emit_connection("disconnected", reason="requested")
        return {"state": "disconnected"}

    def _drop_transport(self) -> None:
        self._on_disconnecting()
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

    # --- poller (keepalive + knob events; the engine never calls start_keepalive) ---------

    def _on_connected(self) -> None:
        t = self._transport
        interval = self._poll_interval
        if interval is None:
            interval = getattr(t, "keepalive_interval_s", 0.45)
        self._poller = Poller(self._xact, self.emit, interval, lambda: set(self.topics),
                              self._lost)
        self._poller.start()

    def _on_disconnecting(self) -> None:
        p, self._poller = self._poller, None
        if p is not None:
            p.stop()

    def _lost(self, reason: str) -> None:
        """Called from the poller thread after repeated keepalive timeouts."""
        with self._lock:
            if self._state != "connected":
                return
            self._drop_transport()
            self._state = "disconnected"
            self._emit_connection("disconnected", reason=reason)

    # --- device access ------------------------------------------------------------------

    def _xact(self, pkt: bytes | bytearray) -> bytes:
        with self._lock:
            t = self._transport
            if self._state != "connected" or t is None:
                raise rpc.RpcError(rpc.NOT_CONNECTED)
        return t.transact(bytes(pkt))

    def _read_block(self, ch: int) -> bytes:
        resp = self._xact(P.build_read_channel(ch))
        ip = P.InPacket(resp)
        if ip.is_ack_short:
            raise rpc.RpcError(rpc.TRANSPORT_ERROR,
                               data={"detail": "device refused READ_BLOCK (session not open?)"})
        return ip.data[: ip.data_len]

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
            p.tick()  # emit the current knob state right away
