"""JSON shapes of the engine API (data-model.md): decoded blocks -> plain dicts."""

import struct
from typing import Any

from octapro.logging import warn_unknown
from octapro.protocol import packet as P
from octapro.protocol.channel import ChannelBlock, MasterBlock
from octapro.protocol.constants import (
    FILTER_TYPE_NAMES,
    KNOWN_SLOPES,
    ROUTING_ROW_LEN,
    SLOPE_STEP_DB,
)

_TYPE_JSON = {0: "lr", 1: "bessel", 2: "butterworth"}

# Enum names of the main-window methods -> builder codes (data-model.md "Enumerations").
SPEAKER_TYPES = ("hf", "mf", "lf", "mhf", "mlf", "ff")  # codes 1..6 (speaker_type_code)
LOW_SOURCES = {"high_level": 0, "low_level": 1, "optical": 2, "usb_audio": 3}
HIGH_SOURCES = {"bluetooth": 0, "usb_disk": 1}
DELAY_UNITS = {"ms": 0, "cm": 1, "inch": 2}
SENSITIVITY = {"6v": 0, "20v": 1, "36v": 2}


def slope_json(code: int, context: str) -> int | str:
    """dB/oct for a known slope code, else "unknown:<hex>" (logged for research)."""
    if code in KNOWN_SLOPES:
        return (code + 1) * SLOPE_STEP_DB
    warn_unknown("engine_slope_code", f"0x{code:02x}", context)
    return f"unknown:{code:02x}"


def type_json(code: int, context: str) -> str:
    if code in _TYPE_JSON and code in FILTER_TYPE_NAMES:
        return _TYPE_JSON[code]
    warn_unknown("engine_filter_type", f"0x{code:02x}", context)
    return f"unknown:{code:02x}"


def crossover_json(freq_hz: float, slope_code: int, type_code: int, what: str) -> dict[str, Any]:
    return {
        "freq_hz": round(freq_hz, 2),
        "slope_db_oct": slope_json(slope_code, what),
        "type": type_json(type_code, what),
    }


def routing_state(row: bytes) -> dict[str, Any]:
    """RoutingState (data-model.md): the CMD 0x20 row as hex plus decoded crosspoint levels."""
    return {"row_hex": bytes(row).hex(), "levels": P.routing_levels(row)}


def channel_state(block: ChannelBlock, ch: int, include_raw: bool = False) -> dict[str, Any]:
    state: dict[str, Any] = {
        "ch": ch,
        "gain_db": round(block.gain_db, 3),
        "delay_ms": round(block.delay_ms, 4),
        "muted": block.muted,
        "phase_inverted": block.phase_inverted,
        "speaker_type": block.speaker_type_byte,
        "hpf": crossover_json(block.hpf_freq_hz, block.hpf_slope_byte, block.hpf_type_byte,
                              f"ch={ch} hpf"),
        "lpf": crossover_json(block.lpf_freq_hz, block.lpf_slope_byte, block.lpf_type_byte,
                              f"ch={ch} lpf"),
        "eq": [
            {
                "band": b.index + 1,
                "freq_hz": round(b.freq_hz, 2),
                "gain_db": round(b.gain_db, 1),
                "q": round(b.q, 1),
            }
            for b in block.eq_bands
        ],
        "eq_bypass": None,  # not carried by the channel block
    }
    if len(block.raw) >= ROUTING_ROW_LEN:
        state["routing"] = routing_state(P.routing_row_from_block(block.raw))
    if include_raw:
        state["raw_hex"] = block.raw.hex()
    return state


def master_state(block: MasterBlock) -> dict[str, Any]:
    return {
        "volume_db": round(block.volume_db, 3),
        "preset_slot": block.preset_slot if 1 <= block.preset_slot <= 6 else None,
        "noise_gate_db": round(block.noise_gate_db, 3),
        "firmware": block.firmware,
    }


def f32(pkt: bytes | bytearray, off: int = 7) -> float:
    return float(struct.unpack_from("<f", pkt, off)[0])
