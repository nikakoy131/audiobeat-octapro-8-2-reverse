class OctaProError(Exception):
    pass


class DeviceNotFound(OctaProError):
    pass


class ChecksumMismatch(OctaProError):
    def __init__(self, expected: int, got: int, context: str = "") -> None:
        self.expected = expected
        self.got = got
        detail = f" ({context})" if context else ""
        super().__init__(
            f"checksum mismatch: expected 0x{expected:02x}, got 0x{got:02x}{detail}"
        )


class UnknownStatus(OctaProError):
    def __init__(self, status: int) -> None:
        self.status = status
        super().__init__(f"unknown IN status 0x{status:04x}")


class ParseError(OctaProError):
    pass


class TransportTimeout(OctaProError):
    pass


class UnsupportedTransport(OctaProError):
    """The requested transport cannot run on this platform or in this context."""


class LinkLost(OctaProError):
    """The link is gone (BLE disconnect callback, simulated disconnect); not a timeout."""


class BleUnavailable(OctaProError):
    """bleak or its OS backend is missing or failed to import."""


class AdapterOff(OctaProError):
    """No Bluetooth adapter, or it is switched off.

    `reason`: powered_off | no_adapter | no_central | unknown (None when not known).
    """

    def __init__(self, message: str = "", reason: str | None = None) -> None:
        super().__init__(message)
        self.reason = reason


class PermissionDenied(OctaProError):
    """The OS denied Bluetooth access.

    `reason`: denied | restricted | unknown (None when not known).
    """

    def __init__(self, message: str = "", reason: str | None = None) -> None:
        super().__init__(message)
        self.reason = reason


class UsbLibraryMissing(OctaProError):
    """No libusb could be loaded (pyusb NoBackendError): not the same as "no amplifier"."""
