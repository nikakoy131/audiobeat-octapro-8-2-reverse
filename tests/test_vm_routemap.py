"""Offline tests for app/vm/routemap.py (ref-dialogs shim log -> route-map.json)."""

import json
import sys
from pathlib import Path

from octapro.protocol import packet as P

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app" / "vm"))

import routemap  # noqa: E402


def _req(pkt: bytes) -> str:
    return "    req: " + bytes(pkt).ljust(256, b"\x00").hex(" ")


def _log(items) -> str:
    lines = []
    for i, val in enumerate(items):
        if isinstance(val, str):
            lines.append(f"### {val}")
        else:
            lines.append(f"[12:00:{i:02d}] SET_REPORT id=1 cmd=0x{val[2]:02x} [x] known")
            lines.append(_req(val))
    return "\n".join(lines) + "\n"


def _row(ch: int, changes: dict[str, int]) -> bytes:
    return bytes(P.build_routing_row(ch, bytes(29), changes))


def test_in_bank_from_changed_crosspoint_byte():
    log = _log([
        "in:high_level:37", _row(3, {"HL-3": 37}),
        "in:low_level:38", _row(4, {"LL-4": 38}),
        "in:optical:39", _row(5, {"LL-5": 39}),
        "in:usb_audio:40", _row(6, {"HL-6": 40}),
    ])
    m = routemap.build_route_map(log)
    assert m["in_bank"] == {"high_level": "HL", "low_level": "LL", "optical": "LL",
                            "usb_audio": "HL"}


def test_in_bank_unknown_when_no_packet():
    m = routemap.build_route_map(_log(["in:optical:39"]))
    assert m["in_bank"]["optical"] is None


def test_matrix_rst_rows_or_none():
    rows = _log(["matrix-rst", _row(1, {"HL-1": 5}), _row(2, {"HL-1": 5})])
    m = routemap.build_route_map(rows)
    assert len(m["rst"]["packets"]) == 2 and m["rst"]["dialog"] is False
    none = routemap.build_route_map(_log(["matrix-rst", "matrix-rst-dialog"]))
    assert none["rst"]["packets"] == [] and none["rst"]["dialog"] is True


def test_eq_rst_dialog_from_missing_write():
    no_write = routemap.build_route_map(_log(["eq-rst", "route on"]))
    assert no_write["eq_rst_dialog"] is True
    wrote = routemap.build_route_map(_log(["eq-rst", bytes(P.build_eq_reset(1)), "route on"]))
    assert wrote["eq_rst_dialog"] is False


def test_main_writes_json(tmp_path: Path):
    (tmp_path / "shim.log").write_text(_log(["eq-rst"]))
    out = tmp_path / "route-map.json"
    assert routemap.main([str(tmp_path / "shim.log"), str(out)]) == 0
    assert json.loads(out.read_text())["eq_rst_dialog"] is True
