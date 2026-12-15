"""Persistent transport selection — which link (USB, BLE or the OS HID layer) `octaproctl` talks
to the device over, and its address, so commands don't need a flag on every
invocation.

Config file (JSON), one per user, following the same per-OS convention as the
research log (see `logging.py:default_research_log_path`):
    macOS:  ~/Library/Application Support/octapro/config.json
    Linux:  ${XDG_CONFIG_HOME:-~/.config}/octapro/config.json

Precedence for the *effective* transport on any command: an explicit
`--transport`/`--address` CLI override > the saved config > default ("usb").
`octapro.transport.resolve()` applies this; see README.md "Transports".
"""

import json
import os
import platform
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

# "hid" = the OS HID layer (Linux hidraw; used with the emulator). "fake" is an in-memory
# amplifier for the engine/tests and "ble-sim" its simulated BLE peripheral: both are accepted
# only as an explicit override, never saved.
TransportKind = Literal["usb", "ble", "hid", "fake", "ble-sim"]
_SAVED_KINDS = ("usb", "ble", "hid")
_ALL_KINDS = (*_SAVED_KINDS, "fake", "ble-sim")

DEFAULT_BLE_NAME = "AB OctaPro BLE"


@dataclass
class BleConfig:
    address: str | None = None
    name: str = DEFAULT_BLE_NAME


@dataclass
class UsbConfig:
    device_index: int = 0


@dataclass
class AppConfig:
    """The desktop app's own choice (`usb` | `ble`); independent of the CLI's `transport`."""

    transport: Literal["usb", "ble"] = "usb"
    extra: dict[str, Any] = field(default_factory=dict)  # unknown keys, preserved on save


@dataclass
class Config:
    transport: TransportKind = "usb"
    ble: BleConfig = field(default_factory=BleConfig)
    usb: UsbConfig = field(default_factory=UsbConfig)
    app: AppConfig = field(default_factory=AppConfig)
    extra: dict[str, Any] = field(default_factory=dict)  # unknown top-level keys, preserved


@dataclass
class ResolvedTransport:
    kind: TransportKind
    address: str | None  # BLE address/name; unused otherwise
    device_index: int  # USB/HID device index; unused for BLE


def config_path() -> Path:
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "octapro" / "config.json"
    if system == "Windows":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "octapro" / "config.json"
    xdg = os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    return Path(xdg) / "octapro" / "config.json"


def _legacy_windows_path() -> Path:
    """Where releases before the Windows branch looked (`~/.config/octapro/config.json`)."""
    return Path.home() / ".config" / "octapro" / "config.json"


_KNOWN_TOP = ("transport", "ble", "usb", "app")


def load_config(path: Path | None = None) -> Config:
    """Load the saved config, or defaults (transport=usb) if none exists/is invalid."""
    p = path or config_path()
    if not p.exists() and path is None and platform.system() == "Windows":
        legacy = _legacy_windows_path()
        if legacy.exists():
            p = legacy  # read once; the next save writes the new location
    if not p.exists():
        return Config()
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return Config()
    if not isinstance(raw, dict):
        return Config()
    ble_raw = raw.get("ble") or {}
    usb_raw = raw.get("usb") or {}
    app_raw: dict[str, Any] = raw["app"] if isinstance(raw.get("app"), dict) else {}
    ble = BleConfig(
        address=ble_raw.get("address"), name=ble_raw.get("name", DEFAULT_BLE_NAME)
    )
    usb = UsbConfig(device_index=usb_raw.get("device_index", 0))
    transport = raw.get("transport", "usb")
    if transport not in _SAVED_KINDS:
        transport = "usb"
    app_transport = app_raw.get("transport", "usb")
    app = AppConfig(
        transport=cast(Literal["usb", "ble"], app_transport if app_transport in ("usb", "ble")
                       else "usb"),
        extra={k: v for k, v in app_raw.items() if k != "transport"},
    )
    extra = {k: v for k, v in raw.items() if k not in _KNOWN_TOP}
    return Config(transport=cast(TransportKind, transport), ble=ble, usb=usb, app=app,
                  extra=extra)


def save_config(cfg: Config, path: Path | None = None) -> Path:
    """Write `cfg` as JSON to `path` (or the default config path)."""
    if cfg.transport not in _SAVED_KINDS:
        raise ValueError(f"transport {cfg.transport!r} cannot be saved (use usb, ble or hid)")
    p = path or config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {
        **cfg.extra,
        "transport": cfg.transport,
        "ble": asdict(cfg.ble),
        "usb": asdict(cfg.usb),
        "app": {**cfg.app.extra, "transport": cfg.app.transport},
    }
    p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return p


def resolve_transport(
    override_transport: str | None = None,
    override_address: str | None = None,
    cfg: Config | None = None,
) -> ResolvedTransport:
    """Effective transport selection: CLI override > saved config > default (usb)."""
    cfg = cfg or load_config()
    kind = override_transport or cfg.transport
    if kind not in _ALL_KINDS:
        raise ValueError(f"transport must be one of {', '.join(_ALL_KINDS)}, got {kind!r}")
    if kind == "ble":
        address = override_address or cfg.ble.address
        return ResolvedTransport(kind="ble", address=address, device_index=cfg.usb.device_index)
    return ResolvedTransport(
        kind=cast(TransportKind, kind),
        address=override_address,
        device_index=cfg.usb.device_index,
    )
