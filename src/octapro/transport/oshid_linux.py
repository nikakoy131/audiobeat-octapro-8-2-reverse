"""Linux hidraw backend for `HidLayerTransport`.

Finds the amplifier's vendor-defined HID interface (usage page 0xFF00) among
`/sys/class/hidraw/*`, opens its `/dev/hidrawN` node and does the two-step exchange:
`write()` of a 257-byte output report, then the `HIDIOCGINPUT` ioctl to fetch the
answering input report. The ioctl blocks until the device answers; the kernel gives up
after a few seconds with `EIO`/`ETIMEDOUT`, which becomes `TransportTimeout`.

The OS calls are injectable so the logic is testable without any device.
"""

import errno
import fcntl
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from octapro.errors import DeviceNotFound, TransportTimeout
from octapro.protocol.constants import PID, VID

# usage page 0xFF00 (vendor defined) as the first item of the report descriptor
_VENDOR_USAGE_PAGE = bytes.fromhex("0600ff")

_IOC_WRITE = 1
_IOC_READ = 2


def _ioc(direction: int, type_char: str, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord(type_char) << 8) | nr


def HIDIOCGINPUT(length: int) -> int:  # noqa: N802 - mirrors the kernel macro name
    """ioctl request number to read an input report via GET_REPORT (Linux >= 5.11)."""
    return _ioc(_IOC_READ | _IOC_WRITE, "H", 0x0A, length)


class LinuxHidrawBackend:
    def __init__(
        self,
        sysfs_root: Path = Path("/sys/class/hidraw"),
        dev_root: Path = Path("/dev"),
        os_open: Callable[[str, int], int] = os.open,
        os_write: Callable[[int, bytes], int] = os.write,
        ioctl: Callable[..., Any] = fcntl.ioctl,
        os_close: Callable[[int], None] = os.close,
    ) -> None:
        self._sysfs = sysfs_root
        self._dev = dev_root
        self._os_open = os_open
        self._os_write = os_write
        self._ioctl = ioctl
        self._os_close = os_close
        self._fd: int | None = None

    def enumerate(self) -> list[str]:
        want = f"HID_ID=0003:{VID:08X}:{PID:08X}"
        found: list[str] = []
        if not self._sysfs.is_dir():
            return found
        nodes = sorted(self._sysfs.iterdir(), key=lambda p: (len(p.name), p.name))
        for node in nodes:
            try:
                uevent = (node / "device" / "uevent").read_text()
                rd = (node / "device" / "report_descriptor").read_bytes()
            except OSError:
                continue
            if want not in uevent.upper():
                continue
            if rd[:3] != _VENDOR_USAGE_PAGE:
                continue
            found.append(str(self._dev / node.name))
        return found

    def open(self, path: str) -> None:
        try:
            self._fd = self._os_open(path, os.O_RDWR)
        except OSError as e:
            raise DeviceNotFound(f"cannot open {path}: {e}") from e

    def write_output(self, report: bytes) -> None:
        assert self._fd is not None
        try:
            self._os_write(self._fd, report)
        except OSError as e:
            raise TransportTimeout(f"hidraw write failed: {e}") from e

    def get_input(self, length: int) -> bytes:
        assert self._fd is not None
        buf = bytearray(length)  # buf[0] = 0 selects report ID 0
        try:
            n = self._ioctl(self._fd, HIDIOCGINPUT(length), buf, True)
        except OSError as e:
            if e.errno in (errno.EIO, errno.ETIMEDOUT, errno.EPIPE):
                raise TransportTimeout(f"No response from device: {e}") from e
            raise
        if isinstance(n, int) and n == length - 1:
            # No report-ID prefix: uhid (the emulator) hands back the bare payload at buf[0],
            # while the usbhid driver keeps the ID (0) in buf[0] and returns length bytes.
            return b"\x00" + bytes(buf[: length - 1])
        return bytes(buf)

    def close(self) -> None:
        if self._fd is not None:
            self._os_close(self._fd)
            self._fd = None
