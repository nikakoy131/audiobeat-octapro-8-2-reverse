"""Pure logic: analyse a uhid shim log against builders and scenario expectations.

Classification comes from scripts/diff_app_capture.py (imported by path). The expectation
JSON understands:

* ``last_eq_band``: [{ch, band, gain?, gain_tol?=0.05, freq?, freq_tol_pct?=1.0, q?, q_tol?=0.05}]
* ``present``: packet hex prefixes that must appear at least once
* ``absent_addr``: [{cmd, addr, selector?}] no packet with that command and address may appear
* ``addr_for_ch``: [{ch, addr}] a packet at ``addr`` exists and addr == 0x00b7 + ch * 0x100
* ``builder_packets``: [{builder, args} | {helper: "solo_packets", args}] the packets the project's
  builders produce for these arguments appear in the log in this order (other packets such as
  keepalives and reads may be interleaved)
  Feature 003 helpers (the packets the app sends for a dialog action): ``routing_rmw`` [ch,
  {name: pct}] (read-modify-write against the emulator state rebuilt from the log's earlier OUT
  packets), ``bridge_set`` [on], ``preset_recall_seq`` [slot], ``dat_import`` [file relative to
  the run folder]
* ``count_cmd``: [{cmd, addr, selector?, max, window_ms?}] at most ``max`` matching packets in
  total, or in any ``window_ms`` window when given (rate limit of coalesced drags)
* ``read_blocks``: {channels: [..], min_rounds}: every listed channel (0 = master) is read at least
  ``min_rounds`` times (READ_BLOCK, CMD 0x05 byte[6] 0x04, byte[7] = channel)
* ``source``: ``"engine-link-log"`` reads the packets from the engine's link log
  (``OCTAPRO_LINK_LOG``) instead of the shim log; ble-sim traffic never reaches the shim
* ``dump_regex``: [{dump, id, pattern, section?}]: the window text `id` of a dump file matches a regex;
  ``section`` (feature 009: states, items, titles, classes, hidden) matches the JSON text of that
  dump section instead (for ``hidden`` the id is ignored and the whole list is matched)
* ``max_writes``: [{cmd, selector, ch, max, last_db?}]: at most ``max`` writes of that float
  parameter on that channel (coalescing bound of a drag); the last one carries ``last_db``
* ``session_opens``: {min?, max?}: number of session-open packets (one per connect)
* ``reads_after_open``: {channels, skip_last?}: after every session-open (the last one only
  unless ``skip_last``) every listed channel was read before the next open (progressive re-read)
* ``replayed``: [{cmd, selector, ch, db?}]: such a write appears after a reconnect (a session-open
  other than the first) and after that connect's full re-read of channels 0..10
* ``no_writes``: true: no packet other than reads, the session-open packet and CMD 0x04 register
  traffic (keepalive, firmware banner) appears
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


_LINK_LINE = re.compile(r"^(\d\d):(\d\d):(\d\d)(?:\.(\d{1,3}))? (.*)$")


def parse_link_log(text: str) -> list[dict[str, Any]]:
    """Packets of an engine link log (``OCTAPRO_LINK_LOG``): ``> <hex>`` lines and ``session open``.

    Same entry shape as `parse_log`; the session-open packet is synthesised because the engine's
    transport sends it inside ``open()``.
    """
    from octapro.protocol import packet as P

    entries: list[dict[str, Any]] = []
    for line in text.splitlines():
        m = _LINK_LINE.match(line.strip())
        if not m:
            continue
        t = _to_ms(*m.groups()[:4])
        body = m.group(5)
        if body == "session open":
            raw = bytes(P.build_session_open())
        elif body.startswith("> "):
            raw = bytes.fromhex(body[2:].strip())
        else:
            continue
        entries.append({"kind": "packet", "pkt": raw.ljust(256, b"\x00"), "time_ms": t, "marker": ""})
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


def _pad(b: bytes | bytearray) -> bytes:
    return bytes(b).ljust(256, b"\x00")


def _seed_state() -> Any:
    from octapro.transport.amp_state import AmpState, load_fixture

    return AmpState.from_fixture(load_fixture())


def _rmw_packet(state: Any, ch: int, changes: dict[str, int]) -> bytes:
    from octapro.protocol import packet as P

    ip = P.InPacket(state.serve(bytes(P.build_read_channel(ch))))
    row = P.routing_row_from_block(ip.data[: ip.data_len])
    return _pad(P.build_routing_row(ch, row, changes))


Want = tuple[str, Any]  # (label, bytes | callable(state) -> bytes)


def _expected_packets(spec: dict[str, Any], run_dir: Path | None = None) -> list[Want]:
    """The packets one builder_packets item stands for (built with the project's code).

    Items are bytes, or a callable taking the emulator state rebuilt from the packets that came
    earlier in the log (routing read-modify-write).
    """
    from octapro.commands import write as W
    from octapro.protocol import packet as P

    args = spec.get("args", [])
    label = spec.get("builder") or spec.get("helper") or "?"
    if spec.get("helper") == "routing_rmw":
        ch, changes = args
        return [(f"{label}{tuple(args)}", lambda st, ch=ch, changes=changes: _rmw_packet(st, ch, changes))]
    if spec.get("helper") == "bridge_set":
        return [(label, _pad(P.build_link_reset())), (label, _pad(P.build_bridge(args[0])))]
    if spec.get("helper") == "preset_recall_seq":
        return [(label, _pad(P.build_preset_recall(args[0]))), (label, _pad(P.build_link_reset()))]
    if spec.get("helper") == "dat_import":
        from octapro.commands.preset_io import dat_channel_packets
        from octapro.protocol.dat import parse_dat

        if run_dir is None:
            raise ValueError("dat_import needs the run folder")
        preset = parse_dat(run_dir / args[0])
        return [(f"{label}[{i}]", _pad(p)) for i, p in enumerate(
            pkt for ch in preset.channels for _, pkt in dat_channel_packets(ch))]
    if "helper" in spec:
        fn = getattr(W, spec["helper"])
        return [(f"{label}{tuple(args)}", _pad(p)) for _, p in fn(*args)]
    fn = getattr(P, spec["builder"])
    return [(f"{label}{tuple(args)}", _pad(fn(*args)))]


def _exp_builder_packets(pkts: list[bytes], specs: list[dict], run_dir: Path | None = None) -> dict:
    name = "builder_packets"
    wanted: list[Want] = []
    for sp in specs:
        label = sp.get("builder") or sp.get("helper")
        try:
            wanted += _expected_packets(sp, run_dir)
        except Exception as exc:  # unknown builder, bad arguments, missing file
            return {"name": name, "ok": False, "detail": f"{label}: {type(exc).__name__}: {exc}"}
    state = _seed_state()  # follows the log so a routing row is built from what the amp then held
    pos = 0
    for label, want in wanted:
        while pos < len(pkts):
            cand = want(state) if callable(want) else want
            if pkts[pos] == cand:
                break
            state.apply(pkts[pos])
            pos += 1
        if pos == len(pkts):
            return {"name": name, "ok": False, "detail": f"not found in order: {label}"}
        state.apply(pkts[pos])
        pos += 1
    return {"name": name, "ok": True, "detail": f"{len(wanted)} packet(s) found in order"}


def _exp_count_cmd(entries: list[dict], e: dict) -> dict:
    cmd, addr = _num(e["cmd"]), _num(e["addr"])
    sel = _num(e["selector"]) if "selector" in e else None
    hits = [x for x in entries if x["kind"] == "packet" and x["pkt"][2] == cmd
            and _addr(x["pkt"]) == addr and (sel is None or x["pkt"][6] == sel)]
    name = f"count_cmd 0x{cmd:02x} addr 0x{addr:04x}" + (f" sel 0x{sel:02x}" if sel is not None else "")
    limit, win = e["max"], e.get("window_ms")
    if win is None:
        return {"name": name, "ok": len(hits) <= limit, "detail": f"{len(hits)} packet(s), max {limit}"}
    times = [h["time_ms"] for h in hits if h["time_ms"] is not None]
    worst = 0
    for i, t0 in enumerate(times):
        worst = max(worst, sum(1 for t in times[i:] if t - t0 < win))
    return {"name": name, "ok": worst <= limit,
            "detail": f"{len(hits)} packet(s), at most {worst} in {win} ms (max {limit})"}


def _is_read_or_open(p: bytes) -> bool:
    if p[2] == 0x04:
        return True
    return p[2] == 0x05 and (p[6] == 0x04 or (p[6] | (p[7] << 8)) == 0x1103)


def _exp_read_blocks(pkts: list[bytes], e: dict) -> dict:
    need = e.get("min_rounds", 1)
    short = []
    for ch in e["channels"]:
        n = sum(1 for p in pkts if p[2] == 0x05 and _addr(p) == 0x00B0 and p[6] == 0x04 and p[7] == ch)
        if n < need:
            short.append(f"ch{ch}: {n}")
    return {"name": f"read_blocks x{need}", "ok": not short,
            "detail": ("too few reads: " + ", ".join(short)) if short else "every channel read"}


def _is_open(p: bytes) -> bool:
    return p[2] == 0x05 and (p[6] | (p[7] << 8)) == 0x1103


def _read_ch(p: bytes) -> int | None:
    if p[2] == 0x05 and _addr(p) == 0x00B0 and p[6] == 0x04:
        return p[7]
    return None


def _float_write(p: bytes, e: dict) -> bool:
    return (p[2] == _num(e["cmd"]) and _addr(p) == 0x00B7 + e["ch"] * 0x100
            and p[6] == _num(e["selector"]))


def _exp_max_writes(pkts: list[bytes], e: dict) -> dict:
    name = f"max_writes {e['cmd']} sel {e['selector']} ch{e['ch']}"
    hits = [p for p in pkts if _float_write(p, e)]
    errs = []
    if len(hits) > e["max"]:
        errs.append(f"{len(hits)} writes, max {e['max']}")
    if "last_db" in e:
        if not hits:
            errs.append("no write")
        else:
            last = struct.unpack_from("<f", hits[-1], 7)[0]
            if abs(last - e["last_db"]) > 0.06:
                errs.append(f"last {last:.2f} != {e['last_db']}")
    return {"name": name, "ok": not errs, "detail": "; ".join(errs) or f"{len(hits)} write(s)"}


def _exp_session_opens(pkts: list[bytes], e: dict) -> dict:
    n = sum(1 for p in pkts if _is_open(p))
    ok = n >= e.get("min", 0) and n <= e.get("max", 1 << 30)
    return {"name": "session_opens", "ok": ok, "detail": f"{n} session-open packet(s)"}


def _exp_reads_after_open(pkts: list[bytes], e: dict) -> dict:
    opens = [i for i, p in enumerate(pkts) if _is_open(p)]
    ends = [*opens[1:], len(pkts)]
    spans = list(zip(opens, ends, strict=True))
    if e.get("skip_last"):
        spans = spans[:-1]
    bad = []
    for n, (a, b) in enumerate(spans, start=1):
        got = {c for c in (_read_ch(p) for p in pkts[a:b]) if c is not None}
        missing = [c for c in e["channels"] if c not in got]
        if missing:
            bad.append(f"open {n}: missing {missing}")
    return {"name": "reads_after_open", "ok": bool(spans) and not bad,
            "detail": "; ".join(bad) or f"{len(spans)} connect(s) fully re-read"}


def _exp_replayed(pkts: list[bytes], e: dict) -> dict:
    name = f"replayed {e['cmd']} sel {e['selector']} ch{e['ch']}"
    opens = [i for i, p in enumerate(pkts) if _is_open(p)]
    for o in opens[1:]:
        seen: set[int] = set()
        for p in pkts[o + 1:]:
            c = _read_ch(p)
            if c is not None:
                seen.add(c)
            if (_float_write(p, e) and set(range(11)) <= seen
                    and ("db" not in e or abs(struct.unpack_from("<f", p, 7)[0] - e["db"]) <= 0.06)):
                return {"name": name, "ok": True, "detail": "replayed after the re-read"}
            if _is_open(p):
                break
    return {"name": name, "ok": False, "detail": "no matching write after a reconnect's re-read"}


def exp_dump_regex(run_dir: Path | None, items: list[dict]) -> dict:
    """Each item: the text of window value `id` in dump file `dump` matches `pattern`."""
    import json

    bad = []
    for it in items:
        path = (run_dir or Path(".")) / it["dump"]
        if not path.is_file():
            bad.append(f"{it['dump']}: missing")
            continue
        dump = json.loads(path.read_text())
        section = it.get("section", "values")
        if section == "hidden":
            got: Any = dump.get("hidden", [])
        else:
            got = dump.get(section, {}).get(it["id"], "")
        text = got if isinstance(got, str) else json.dumps(got, sort_keys=True)
        if not re.search(it["pattern"], text):
            bad.append(f"{it['id']}: {text!r} !~ {it['pattern']}")
    return {"name": "dump_regex", "ok": not bad, "detail": "; ".join(bad) or f"{len(items)} text(s) match"}


def _exp_file(f: dict, run_dir: Path | None) -> dict:
    """A file the app wrote (copied back into the run folder): size and, for a .dat, its parse."""
    name = f"file {f['name']}"
    path = (run_dir or Path(".")) / f["name"]
    if not path.is_file():
        return {"name": name, "ok": False, "detail": "missing"}
    size = path.stat().st_size
    if "size" in f and size != f["size"]:
        return {"name": name, "ok": False, "detail": f"{size} bytes, expected {f['size']}"}
    if "dat_channels" in f:
        from octapro.protocol.dat import parse_dat

        try:
            n = len(parse_dat(path).channels)
        except Exception as exc:  # corrupt export
            return {"name": name, "ok": False, "detail": f"parse failed: {exc}"}
        if n != f["dat_channels"]:
            return {"name": name, "ok": False, "detail": f"{n} channels, expected {f['dat_channels']}"}
    return {"name": name, "ok": True, "detail": f"{size} bytes"}


def analyse(text: str, expect: dict[str, Any], run_dir: Path | None = None) -> dict[str, Any]:
    entries = parse_link_log(text) if expect.get("source") == "engine-link-log" else parse_log(text)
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
        sel = _num(a["selector"]) if "selector" in a else None
        hits = [p for p in pkts if p[2] == cmd and _addr(p) == addr and (sel is None or p[6] == sel)]
        exps.append({"name": f"absent cmd 0x{cmd:02x} addr 0x{addr:04x}"
                     + (f" sel 0x{sel:02x}" if sel is not None else ""), "ok": not hits,
                     "detail": f"{len(hits)} packet(s)"})
    if expect.get("builder_packets"):
        exps.append(_exp_builder_packets(pkts, expect["builder_packets"], run_dir))
    for c in expect.get("count_cmd", []):
        exps.append(_exp_count_cmd(entries, c))
    if expect.get("read_blocks"):
        exps.append(_exp_read_blocks(pkts, expect["read_blocks"]))
    for m in expect.get("max_writes", []):
        exps.append(_exp_max_writes(pkts, m))
    if expect.get("session_opens"):
        exps.append(_exp_session_opens(pkts, expect["session_opens"]))
    if expect.get("reads_after_open"):
        exps.append(_exp_reads_after_open(pkts, expect["reads_after_open"]))
    if expect.get("dump_regex"):
        exps.append(exp_dump_regex(run_dir, expect["dump_regex"]))
    for r in expect.get("replayed", []):
        exps.append(_exp_replayed(pkts, r))
    for f in expect.get("files", []):
        exps.append(_exp_file(f, run_dir))
    if expect.get("no_writes"):
        writes = [p for p in pkts if not _is_read_or_open(p)]
        exps.append({"name": "no_writes", "ok": not writes,
                     "detail": f"{len(writes)} write packet(s)" +
                               (f", first cmd 0x{writes[0][2]:02x} addr 0x{_addr(writes[0]):04x}" if writes else "")})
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
