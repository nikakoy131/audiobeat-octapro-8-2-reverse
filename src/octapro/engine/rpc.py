"""JSON-RPC 2.0 framing for the engine: one compact JSON object per line.

Rules (contracts/engine-api.md "Framing rules"): every request gets exactly one reply (engine-local
requests at once, device requests from the device worker, so replies may come out of order: pair
them by id); events carry no id; a line that is not JSON gets -32700 with id null;
a JSON value that is not a valid request gets -32600; lines over 64 KiB are discarded with
-32600; EOF means shutdown.
"""

import json
import threading
from typing import Any, Protocol, TextIO

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
NOT_CONNECTED = -32001
DEVICE_NOT_FOUND = -32002
TIMEOUT = -32003
OUT_OF_RANGE = -32004
FORBIDDEN = -32005
TRANSPORT_ERROR = -32006
UNSUPPORTED_TRANSPORT = -32007
BUSY = -32008
FILE_ERROR = -32009
BLE_UNAVAILABLE = -32010
ADAPTER_OFF = -32011
PERMISSION_DENIED = -32012
CANCELLED = -32013
USB_LIBRARY_MISSING = -32014

NAMES = {
    PARSE_ERROR: "PARSE_ERROR",
    INVALID_REQUEST: "INVALID_REQUEST",
    METHOD_NOT_FOUND: "METHOD_NOT_FOUND",
    INVALID_PARAMS: "INVALID_PARAMS",
    NOT_CONNECTED: "NOT_CONNECTED",
    DEVICE_NOT_FOUND: "DEVICE_NOT_FOUND",
    TIMEOUT: "TIMEOUT",
    OUT_OF_RANGE: "OUT_OF_RANGE",
    FORBIDDEN: "FORBIDDEN",
    TRANSPORT_ERROR: "TRANSPORT_ERROR",
    UNSUPPORTED_TRANSPORT: "UNSUPPORTED_TRANSPORT",
    BUSY: "BUSY",
    FILE_ERROR: "FILE_ERROR",
    BLE_UNAVAILABLE: "BLE_UNAVAILABLE",
    ADAPTER_OFF: "ADAPTER_OFF",
    PERMISSION_DENIED: "PERMISSION_DENIED",
    CANCELLED: "CANCELLED",
    USB_LIBRARY_MISSING: "USB_LIBRARY_MISSING",
}

MAX_LINE = 64 * 1024


class RpcError(Exception):
    def __init__(self, code: int, message: str | None = None, data: dict[str, Any] | None = None):
        self.code = code
        self.message = message or NAMES.get(code, "ERROR")
        self.data = data
        super().__init__(f"{self.message} ({code})")

    def to_obj(self) -> dict[str, Any]:
        err: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.data is not None:
            err["data"] = self.data
        return err


def dumps(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


class MessageWriter:
    """Thread-safe writer of whole lines (replies from the main loop, events from the poller)."""

    def __init__(self, stream: TextIO) -> None:
        self._stream = stream
        self._lock = threading.Lock()

    def send(self, obj: dict[str, Any]) -> None:
        line = dumps(obj) + "\n"
        with self._lock:
            self._stream.write(line)
            self._stream.flush()

    def send_reply(self, req_id: int, result: Any) -> None:
        self.send({"jsonrpc": "2.0", "id": req_id, "result": result})

    def send_error(self, req_id: int | None, err: RpcError) -> None:
        self.send({"jsonrpc": "2.0", "id": req_id, "error": err.to_obj()})

    def send_event(self, method: str, params: dict[str, Any]) -> None:
        self.send({"jsonrpc": "2.0", "method": method, "params": params})


class Engine(Protocol):
    stop_requested: bool

    def call(self, method: str, params: dict[str, Any]) -> Any: ...


def parse_request(obj: Any) -> tuple[int, str, dict[str, Any]]:
    """Validate a decoded JSON value as a request; raises RpcError(INVALID_REQUEST).

    The error's `data` carries `{"id": <valid id or None>}` so the reply can echo a valid id.
    """
    req_id = None
    if isinstance(obj, dict):
        i = obj.get("id")
        if isinstance(i, int) and not isinstance(i, bool) and i > 0:
            req_id = i
    bad = RpcError(INVALID_REQUEST, data={"id": req_id})
    if not isinstance(obj, dict) or obj.get("jsonrpc") != "2.0":
        raise bad
    if req_id is None or not isinstance(obj.get("method"), str):
        raise bad
    params = obj.get("params", {})
    if not isinstance(params, dict):
        raise bad
    return req_id, obj["method"], params


def serve(inp: TextIO, writer: MessageWriter, engine: Engine, max_line: int = MAX_LINE) -> None:
    while True:
        line = inp.readline(max_line + 1)
        if line == "":
            drain = getattr(engine, "drain", None)
            if drain is not None:
                drain()  # answer everything already queued before exiting
            return  # EOF = shutdown
        if len(line) > max_line and not line.endswith("\n"):
            while line and not line.endswith("\n"):  # discard the rest of the long line
                line = inp.readline(max_line)
            writer.send_error(None, RpcError(INVALID_REQUEST, data={"detail": "line too long"}))
            continue
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            writer.send_error(None, RpcError(PARSE_ERROR))
            continue
        try:
            req_id, method, params = parse_request(obj)
        except RpcError as e:
            rid = (e.data or {}).get("id")
            writer.send_error(rid, RpcError(INVALID_REQUEST))
            continue
        dispatch = getattr(engine, "dispatch", None)
        if dispatch is not None:  # api 2: replies come from the device worker, any order
            def done(result: Any, err: RpcError | None, rid: int = req_id) -> None:
                if err is not None:
                    writer.send_error(rid, err)
                else:
                    writer.send_reply(rid, result)

            dispatch(req_id, method, params, done)
        else:
            try:
                result = engine.call(method, params)
            except RpcError as e:
                writer.send_error(req_id, e)
            else:
                writer.send_reply(req_id, result)
        if engine.stop_requested:
            return
