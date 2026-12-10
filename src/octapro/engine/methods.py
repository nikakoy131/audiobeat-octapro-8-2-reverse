"""Engine method table (contracts/engine-api.md). Extended task by task."""

import platform
import sys
from collections.abc import Callable
from typing import Any

from octapro import __version__
from octapro.engine import API_VERSION, rpc
from octapro.errors import DeviceNotFound, TransportTimeout, UnsupportedTransport

Params = dict[str, Any]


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


class EngineCore:
    """Dispatches requests; holds the connection state (extended in later tasks)."""

    def __init__(self, writer: rpc.MessageWriter | None = None) -> None:
        self.writer = writer
        self.stop_requested = False
        self._methods: dict[str, Callable[[Params], Any]] = {
            "engine.hello": self.hello,
            "engine.shutdown": self.shutdown,
        }

    def call(self, method: str, params: Params) -> Any:
        fn = self._methods.get(method)
        if fn is None:
            raise rpc.RpcError(rpc.METHOD_NOT_FOUND, data={"method": method})
        try:
            return fn(params)
        except Exception as exc:  # map core exceptions; RpcError passes through
            raise map_exception(exc) from exc

    def hello(self, params: Params) -> Params:
        return {
            "api_version": API_VERSION,
            "engine_version": __version__,
            "methods": sorted(self._methods),
            "transports": ["usb", "hid", "fake"],
            "platform": sys.platform if sys.platform != "win32" else platform.system().lower(),
        }

    def shutdown(self, params: Params) -> Params:
        self.stop_requested = True
        return {}

    def close(self) -> None:
        """Release the device on exit (extended when connect lands)."""
