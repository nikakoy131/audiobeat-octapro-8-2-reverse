"""Pure logic: analyse a uhid shim log against builders and scenario expectations.

Classification comes from scripts/diff_app_capture.py (imported by path). The expectation
JSON understands:

* ``last_eq_band``: [{ch, band, gain?, gain_tol?=0.05, freq?, freq_tol_pct?=1.0, q?, q_tol?=0.05}]
* ``present``: packet hex prefixes that must appear at least once
* ``absent_addr``: [{cmd, addr}] no packet with that command and address may appear
* ``addr_for_ch``: [{ch, addr}] a packet at ``addr`` exists and addr == 0x00b7 + ch * 0x100
"""
from __future__ import annotations

import importlib.util
import re
import struct
from pathlib import Path
from typing import Any

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "diff_app_capture.py"
_spec = importlib.util.spec_from_file_location("diff_app_capture", _SCRIPT)
assert _spec and _spec.loader
_dac = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_dac)

_TS = re.compile(r"^\[(\d\d):(\d\d):(\d\d)(?:\.(\d{1,3}))?\]")


def _to_ms(h: str, m: str, s: str, frac: str | None) -> float:
    ms = int(frac.ljust(3, "0")) if frac else 0
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + ms


def parse_log(text: str) -> list[dict[str, Any]]:
    """Entries: {"kind": "marker", "label"} and {"kind": "packet", "pkt", "time_ms", "marker"}."""
    entries: list[dict[str, Any]] = []
    now: float | None = None
    marker = ""
    for line in text.splitlines():
        s = line.strip()
        m = _TS.match(s)
        if m:
            now = _to_ms(*m.groups())
        if s.startswith("###"):
            marker = s.lstrip("# ").strip()
            entries.append({"kind": "marker", "label": marker})
        elif s.startswith("req:"):
            raw = bytes.fromhex(s[4:].replace(" ", ""))
            entries.append({"kind": "packet", "pkt": raw.ljust(256, b"\x00"),
                            "time_ms": now, "marker": marker})
    return entries


def _addr(pkt: bytes) -> int:
    return pkt[4] | (pkt[5] << 8)


def _num(v: Any) -> int:
    return int(v, 0) if isinstance(v, str) else int(v)


def _eq_fields(pkt: bytes) -> tuple[int, int, float, float, float]:
    ch, band = pkt[5], pkt[6] - 0x07
    freq = struct.unpack_from("<f", pkt, 7)[0]
    return ch, band, freq, (pkt[11] - 0x78) / 10.0, pkt[12] / 10.0


def _exp_last_eq(pkts: list[bytes], e: dict) -> dict:
    name = f"last_eq_band ch{e['ch']} band{e['band']}"
    found = None
    for p in pkts:
        if p[2] == 0x0A and p[5] == e["ch"] and p[4] == 0xB7 and 0x08 <= p[6] <= 0x26:
            if p[6] - 0x07 == e["band"]:
                found = p
    if found is None:
        return {"name": name, "ok": False, "detail": "no such packet"}
    _, _, freq, gain, q = _eq_fields(found)
    errs = []
    if "gain" in e and abs(gain - e["gain"]) > e.get("gain_tol", 0.05):
        errs.append(f"gain {gain} != {e['gain']}")
    if "freq" in e and abs(freq - e["freq"]) > e["freq"] * e.get("freq_tol_pct", 1.0) / 100:
        errs.append(f"freq {freq:g} != {e['freq']}")
    if "q" in e and abs(q - e["q"]) > e.get("q_tol", 0.05):
        errs.append(f"q {q} != {e['q']}")
    detail = "; ".join(errs) or f"freq {freq:g} gain {gain:+.1f} q {q:.1f}"
    return {"name": name, "ok": not errs, "detail": detail}


def analyse(text: str, expect: dict[str, Any]) -> dict[str, Any]:
    entries = parse_log(text)
    pkts = [e["pkt"] for e in entries if e["kind"] == "packet"]
    counts = {"match": 0, "match_star": 0, "mismatch": 0, "no_builder": 0}
    lines: list[str] = []
    for e in entries:
        if e["kind"] == "marker":
            lines.append(f"### {e['label']}")
            continue
        status, desc, bad = _dac.classify(e["pkt"])
        key = {"MATCH": "match", "MATCH*": "match_star", "MISMATCH": "mismatch",
               "NO-BUILDER": "no_builder", "BUILDER-REJECTS": "mismatch"}[status]
        counts[key] += 1
        lines.append(f"{status:11s} {desc}" + (f" bytes {bad}" if bad else ""))
    exps: list[dict] = []
    for e in expect.get("last_eq_band", []):
        exps.append(_exp_last_eq(pkts, e))
    for hexs in expect.get("present", []):
        want = bytes.fromhex(hexs.replace(" ", ""))
        ok = any(p[: len(want)] == want for p in pkts)
        exps.append({"name": f"present {hexs[:24]}", "ok": ok, "detail": "found" if ok else "absent"})
    for a in expect.get("absent_addr", []):
        cmd, addr = _num(a["cmd"]), _num(a["addr"])
        hits = [p for p in pkts if p[2] == cmd and _addr(p) == addr]
        exps.append({"name": f"absent cmd 0x{cmd:02x} addr 0x{addr:04x}", "ok": not hits,
                     "detail": f"{len(hits)} packet(s)"})
    for a in expect.get("addr_for_ch", []):
        addr = _num(a["addr"])
        formula = 0x00B7 + a["ch"] * 0x100
        hits = [p for p in pkts if _addr(p) == addr and p[2] != 0x04]
        ok = formula == addr and bool(hits)
        exps.append({"name": f"addr_for_ch {a['ch']}", "ok": ok,
                     "detail": f"{len(hits)} packet(s) at 0x{addr:04x}"})
    ok = counts["mismatch"] == 0 and all(x["ok"] for x in exps)
    return {**counts, "expectations": exps, "ok": ok, "lines": lines, "entries": entries}


def to_packet_check(res: dict[str, Any]) -> dict[str, Any]:
    keys = ("match", "match_star", "mismatch", "no_builder", "expectations")
    return {k: res[k] for k in keys}
