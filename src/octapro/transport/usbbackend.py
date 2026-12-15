"""Which libusb pyusb talks to.

The `libusb-package` wheel ships libusb for Linux, macOS (arm64 and x86_64) and Windows, so the
desktop app does not depend on a system install (Homebrew on macOS). When the package or its
library is missing, `get_backend()` returns None and pyusb searches the system as before.
"""

from __future__ import annotations

import importlib
from typing import Any


def get_backend() -> Any:
    """The `libusb-package` backend, or None for pyusb's default system search."""
    try:
        pkg = importlib.import_module("libusb_package")
        return pkg.get_libusb1_backend()
    except Exception:  # ImportError, or the packaged library failing to load
        return None


def _system_backend() -> Any:
    import usb.backend.libusb1 as libusb1

    return libusb1.get_backend()


def describe() -> dict[str, Any]:
    """`engine.hello.usb`: loads a backend, never touches a device."""
    try:
        if get_backend() is not None:
            return {"available": True, "backend": "libusb-package", "error": None}
        if _system_backend() is not None:
            return {"available": True, "backend": "system", "error": None}
        err = "no libusb found (libusb-package missing and no system libusb)"
    except Exception as exc:
        err = f"{type(exc).__name__}: {exc}"
    return {"available": False, "backend": None, "error": err}
