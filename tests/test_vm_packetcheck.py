"""Offline tests for app/vm/packetcheck.py and check_packets.py (shim-log analysis)."""

import json
import sys
from pathlib import Path

import pytest

from octapro.protocol import packet as P

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "vm"))

import check_packets  # noqa: E402
import packetcheck  # noqa: E402


def _req(pkt: bytes) -> str:
    return "    req: " + bytes(pkt).ljust(256, b"\x00").hex(" ")


def _log(items, ms=False):
    """items: ('###', label) or (second, bytes)."""
    lines = []
    for sec, val in items:
        if sec == "###":
            lines.append(f"### {val}")
            continue
        ts = f"12:00:{sec:02d}" + (".250" if ms else "")
        lines.append(f"[{ts}] SET_REPORT id=1 cmd=0x0a [x] known")
        lines.append(_req(val))
    return "\n".join(lines) + "\n"


EQ = P.build_eq_band(1, 12, gain_db=3.0, freq_hz=400, q=2.0)
MUTE = P.build_mute(3, True)


def test_counts_match_mismatch_nobuilder():
    bad = bytearray(EQ)
    bad[11] ^= 0x01  # gain byte differs -> checksum-covered byte differs
    nobuilder = bytearray(256)
    nobuilder[0:2] = b"\xe0\xa2"
    nobuilder[2] = 0x7F
    log = _log([("###", "step one"), (1, EQ), (2, MUTE), (3, bytes(bad)), (4, bytes(nobuilder))])
    res = packetcheck.analyse(log, {})
    assert (res["match"], res["mismatch"], res["no_builder"]) == (2, 1, 1)
    assert res["ok"] is False


def test_match_star_counted_separately():
    stale = bytearray(EQ).ljust(256, b"\x00")
    stale[100] = 0x55  # bytes past the checksum are stale app-buffer data
    res = packetcheck.analyse(_log([(1, bytes(stale))]), {})
    assert res["match_star"] == 1 and res["mismatch"] == 0 and res["ok"] is True


def test_ms_timestamps_parsed():
    entries = packetcheck.parse_log(_log([(5, EQ)], ms=True))
    assert entries[0]["time_ms"] == pytest.approx(((12 * 60) * 60 + 5) * 1000 + 250)
    entries = packetcheck.parse_log(_log([(5, EQ)], ms=False))
    assert entries[0]["time_ms"] == pytest.approx(((12 * 60) * 60 + 5) * 1000)


def test_last_eq_band_expectation():
    first = P.build_eq_band(1, 12, gain_db=-1.0, freq_hz=400, q=2.0)
    log = _log([(1, first), (2, EQ)])
    ok = {"last_eq_band": [{"ch": 1, "band": 12, "gain": 3.0, "freq": 400, "q": 2.0}]}
    res = packetcheck.analyse(log, ok)
    assert res["expectations"][0]["ok"] is True
    wrong = {"last_eq_band": [{"ch": 1, "band": 12, "gain": 3.5, "gain_tol": 0.05}]}
    assert packetcheck.analyse(log, wrong)["expectations"][0]["ok"] is False
    missing = {"last_eq_band": [{"ch": 2, "band": 1, "gain": 0}]}
    assert packetcheck.analyse(log, missing)["expectations"][0]["ok"] is False


def test_present_and_absent_addr():
    log = _log([(1, EQ), (2, MUTE)])
    res = packetcheck.analyse(
        log,
        {
            "present": [bytes(MUTE[:9]).hex()],
            "absent_addr": [{"cmd": "0x0a", "addr": "0x00b7"}],
        },
    )
    assert all(e["ok"] for e in res["expectations"])
    bad = bytearray(EQ)
    bad[4:6] = b"\xb7\x00"
    expect = {"absent_addr": [{"cmd": 10, "addr": "0x00b7"}]}
    res = packetcheck.analyse(_log([(1, bytes(bad))]), expect)
    assert res["expectations"][0]["ok"] is False


def test_addr_for_ch():
    eq5 = P.build_eq_band(5, 1, gain_db=1.0, freq_hz=100, q=1.0)
    res = packetcheck.analyse(_log([(1, eq5)]), {"addr_for_ch": [{"ch": 5, "addr": "0x05b7"}]})
    assert res["expectations"][0]["ok"] is True
    res = packetcheck.analyse(_log([(1, EQ)]), {"addr_for_ch": [{"ch": 5, "addr": "0x05b7"}]})
    assert res["expectations"][0]["ok"] is False


def test_result_shape_matches_data_model():
    res = packetcheck.analyse(_log([(1, EQ)]), {})
    pc = packetcheck.to_packet_check(res)
    assert set(pc) == {"match", "match_star", "mismatch", "no_builder", "expectations"}


def test_check_packets_cli_writes_files(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "shim.log").write_text(_log([(1, EQ), (2, MUTE)]))
    expect = tmp_path / "e.json"
    expect.write_text(json.dumps({"last_eq_band": [{"ch": 1, "band": 12, "gain": 3.0}]}))
    (run / "summary.json").write_text(json.dumps({"scenario": "x", "result": "pass"}))
    assert check_packets.main([str(run), str(expect)]) == 0
    assert "MATCH" in (run / "packets.txt").read_text()
    summ = json.loads((run / "summary.json").read_text())
    assert summ["packet_check"]["match"] == 2 and summ["result"] == "pass"
    expect.write_text(json.dumps({"last_eq_band": [{"ch": 1, "band": 12, "gain": 9.0}]}))
    assert check_packets.main([str(run), str(expect)]) == 1
    assert json.loads((run / "summary.json").read_text())["result"] == "fail"


def test_diff_app_capture_accepts_ms_log(tmp_path):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "dac", ROOT / "scripts" / "diff_app_capture.py"
    )
    dac = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dac)
    for ms in (False, True):
        f = tmp_path / f"log{ms}.txt"
        f.write_text(_log([("###", "a"), (1, EQ)], ms=ms))
        loaded = dac.load_packets(f)
        assert loaded[0] == "### a" and loaded[1][:13] == bytes(EQ[:13])
        assert dac.classify(loaded[1])[0] == "MATCH"


# --- feature 002: builder_packets and count_cmd ----------------------------------------------

def _names(res):
    return {e["name"]: e for e in res["expectations"]}


def test_builder_packets_ordered_subsequence_with_noise_between():
    ka = P.build_keepalive()
    log = _log([("###", "go"), (1, P.build_mute(3, True)), (2, ka), (3, P.build_phase(6, True)),
                (4, P.build_read_channel(1)), (5, P.build_channel_delay(1, 1.5 / 34.0))])
    expect = {"builder_packets": [
        {"builder": "build_mute", "args": [3, True]},
        {"builder": "build_phase", "args": [6, True]},
        {"builder": "build_channel_delay", "args": [1, 1.5 / 34.0]}]}
    res = packetcheck.analyse(log, expect)
    assert all(e["ok"] for e in res["expectations"]), res["expectations"]


def test_builder_packets_order_matters_and_missing_fails():
    log = _log([(1, P.build_phase(6, True)), (2, P.build_mute(3, True))])
    swapped = {"builder_packets": [{"builder": "build_mute", "args": [3, True]},
                                   {"builder": "build_phase", "args": [6, True]}]}
    res = packetcheck.analyse(log, swapped)
    assert not all(e["ok"] for e in res["expectations"])
    missing = {"builder_packets": [{"builder": "build_mute", "args": [4, True]}]}
    assert not packetcheck.analyse(log, missing)["expectations"][0]["ok"]


def test_builder_packets_helper_solo_packets():
    from octapro.commands.write import solo_packets

    log = _log([(i, p) for i, (_, p) in enumerate(solo_packets(3, True))])
    solo = {"helper": "solo_packets", "args": [3, True]}
    ok = packetcheck.analyse(log, {"builder_packets": [solo]})
    assert ok["expectations"][0]["ok"]
    off = {"helper": "solo_packets", "args": [3, False]}
    bad = packetcheck.analyse(log, {"builder_packets": [off]})
    assert not bad["expectations"][0]["ok"]


def test_builder_packets_unknown_builder_is_a_failed_expectation():
    unknown = {"builder_packets": [{"builder": "nope", "args": []}]}
    res = packetcheck.analyse(_log([(1, MUTE)]), unknown)
    assert not res["expectations"][0]["ok"]


def _timed(pairs):
    lines = []
    for ms, pkt in pairs:
        s, frac = divmod(ms, 1000)
        lines.append(f"[12:00:{s:02d}.{frac:03d}] SET_REPORT")
        lines.append(_req(pkt))
    return "\n".join(lines) + "\n"


def test_count_cmd_limits_packets_per_window():
    g = P.build_channel_gain(2, -20.0)
    ok = packetcheck.analyse(_timed([(0, g), (40, g), (80, g)]),
                             {"count_cmd": [{"cmd": "0x08", "addr": "0x02b7", "selector": "0x03",
                                             "max": 1, "window_ms": 33}]})
    assert ok["expectations"][0]["ok"], ok["expectations"]
    burst = packetcheck.analyse(_timed([(0, g), (10, g)]),
                                {"count_cmd": [{"cmd": "0x08", "addr": "0x02b7", "selector": "0x03",
                                                "max": 1, "window_ms": 33}]})
    assert not burst["expectations"][0]["ok"]


def test_count_cmd_without_window_is_a_total_limit():
    g = P.build_channel_gain(2, -20.0)
    total = {"count_cmd": [{"cmd": 8, "addr": "0x02b7", "max": 1}]}
    res = packetcheck.analyse(_timed([(0, g), (500, g)]), total)
    assert not res["expectations"][0]["ok"]


def test_read_blocks_and_no_writes():
    log = _log([(i, P.build_read_channel(c)) for i, c in enumerate([0, 1, 2, 0, 1, 2])]
               + [(7, P.build_keepalive())])
    expect = {"read_blocks": {"channels": [0, 1, 2], "min_rounds": 2}, "no_writes": True}
    res = packetcheck.analyse(log, expect)
    names = _names(res)
    assert names["read_blocks x2"]["ok"] and names["no_writes"]["ok"], res["expectations"]
    few = packetcheck.analyse(log, {"read_blocks": {"channels": [0, 1, 2, 3], "min_rounds": 1}})
    assert not few["expectations"][0]["ok"] and "ch3: 0" in few["expectations"][0]["detail"]
    bad = packetcheck.analyse(_log([(1, P.build_mute(3, True))]), {"no_writes": True})
    assert not _names(bad)["no_writes"]["ok"]


def test_absent_addr_selector_ignores_other_selectors_at_the_same_address():
    log = _log([(1, P.build_read_channel(0)), (2, P.build_channel_flag(1, 0x01, True))])
    spec = {"cmd": "0x05", "selector": "0x01"}
    ok = packetcheck.analyse(log, {"absent_addr": [{**spec, "addr": "0x00b7"}]})
    assert ok["expectations"][0]["ok"]
    bad = packetcheck.analyse(log, {"absent_addr": [{**spec, "addr": "0x01b7"}]})
    assert not bad["expectations"][0]["ok"]


# --- feature 003: routing_rmw, bridge_set, preset_recall_seq, dat_import, dump_values --------

def _seed():
    from octapro.transport.amp_state import AmpState, load_fixture

    return AmpState.from_fixture(load_fixture())


def _rmw(state, ch, changes):
    """The packet the app would send: row read from the (emulated) amp, one crosspoint changed."""
    resp = state.serve(bytes(P.build_read_channel(ch)))
    ip = P.InPacket(resp)
    row = P.routing_row_from_block(ip.data[: ip.data_len])
    pkt = bytes(P.build_routing_row(ch, row, changes))
    state.apply(pkt)
    return pkt


def test_routing_rmw_follows_earlier_packets_of_the_log():
    st = _seed()
    a = _rmw(st, 3, {"HL-3": 40})
    b = _rmw(st, 3, {"BT-R": 0})  # keeps HL-3 = 40 because the first row was applied
    log = _log([("###", "x"), (1, a), (2, b)])
    expect = {"builder_packets": [
        {"helper": "routing_rmw", "args": [3, {"HL-3": 40}]},
        {"helper": "routing_rmw", "args": [3, {"BT-R": 0}]}]}
    res = packetcheck.analyse(log, expect)
    assert res["expectations"][0]["ok"], res["expectations"]
    # a second row built from the seed (HL-3 back at 100) is NOT what the app would send
    fresh = _seed()
    b_wrong = _rmw(fresh, 3, {"BT-R": 0})
    res = packetcheck.analyse(_log([(1, a), (2, b_wrong)]), expect)
    assert not res["expectations"][0]["ok"]


def test_bridge_set_and_preset_recall_seq_helpers():
    log = _log([(1, P.build_link_reset()), (2, P.build_bridge(True)),
                (3, P.build_preset_recall(3)), (4, P.build_link_reset())])
    ok = {"builder_packets": [{"helper": "bridge_set", "args": [True]},
                              {"helper": "preset_recall_seq", "args": [3]}]}
    assert packetcheck.analyse(log, ok)["expectations"][0]["ok"]
    bad = {"builder_packets": [{"helper": "bridge_set", "args": [False]}]}
    assert not packetcheck.analyse(log, bad)["expectations"][0]["ok"]


def test_dat_import_helper_uses_the_run_folder_file(tmp_path):
    from octapro.commands.preset_io import dat_channel_packets
    from octapro.protocol.dat import parse_dat

    src = ROOT / "dsp_m2.dat"
    (tmp_path / "octapro-export.dat").write_bytes(src.read_bytes())
    pk = [p for ch in parse_dat(src).channels for _, p in dat_channel_packets(ch)]
    log = _log([(i % 50, p) for i, p in enumerate(pk)])
    expect = {"builder_packets": [{"helper": "dat_import", "args": ["octapro-export.dat"]}]}
    assert packetcheck.analyse(log, expect, run_dir=tmp_path)["expectations"][0]["ok"]
    assert not packetcheck.analyse(_log([(1, P.build_mute(1, True))]), expect,
                                   run_dir=tmp_path)["expectations"][0]["ok"]
    missing = {"builder_packets": [{"helper": "dat_import", "args": ["nope.dat"]}]}
    assert not packetcheck.analyse(log, missing, run_dir=tmp_path)["expectations"][0]["ok"]


def test_dump_values_items_compare_texts_of_dump_files(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "shim.log").write_text(_log([(1, EQ)]))
    (run / "summary.json").write_text(json.dumps({"scenario": "x", "result": "pass"}))
    (run / "dump-final.json").write_text(json.dumps(
        {"values": {"rt_cell_3_3": "40", "ng_field": "-80.0"}}))
    expect = tmp_path / "e.json"
    good = {"dump_values": [
        {"dump": "dump-final.json", "values": {"rt_cell_3_3": "40", "ng_field": "-80.0"}}]}
    expect.write_text(json.dumps(good))
    assert check_packets.main([str(run), str(expect)]) == 0
    bad = {"dump_values": [{"dump": "dump-final.json", "values": {"rt_cell_3_3": "41"}}]}
    expect.write_text(json.dumps(bad))
    assert check_packets.main([str(run), str(expect)]) == 1
    assert "rt_cell_3_3" in (run / "packets.txt").read_text()
    gone = {"dump_values": [{"dump": "dump-none.json", "values": {"a": "1"}}]}
    expect.write_text(json.dumps(gone))
    assert check_packets.main([str(run), str(expect)]) == 1


def test_files_expectation_checks_size_and_parse(tmp_path):
    src = ROOT / "dsp_m2.dat"
    (tmp_path / "out.dat").write_bytes(src.read_bytes())
    expect = {"files": [{"name": "out.dat", "size": 2387, "dat_channels": 10}]}
    res = packetcheck.analyse(_log([]), expect, run_dir=tmp_path)
    assert res["expectations"][0]["ok"], res["expectations"][0]
    bad = {"files": [{"name": "out.dat", "size": 5}]}
    assert not packetcheck.analyse(_log([]), bad, run_dir=tmp_path)["expectations"][0]["ok"]
    gone = {"files": [{"name": "nope.dat", "size": 1}]}
    assert not packetcheck.analyse(_log([]), gone, run_dir=tmp_path)["expectations"][0]["ok"]


# --- feature 007: coalescing bound, replay after reconnect, session opens ---------------------

OPEN = P.build_session_open()


def _reads(first=0, last=10):
    return [P.build_read_channel(c) for c in range(first, last + 1)]


def _seq(pkts):
    return _timed([(i * 100, p) for i, p in enumerate(pkts)])


def test_max_writes_bounds_the_count_and_checks_the_last_value():
    spec = {"max_writes": [
        {"cmd": "0x08", "selector": "0x03", "ch": 2, "max": 3, "last_db": -12.0}]}
    g = [P.build_channel_gain(2, v) for v in (-30.0, -20.0, -12.0)]
    ok = packetcheck.analyse(_seq(g), spec)
    assert ok["expectations"][0]["ok"], ok["expectations"]
    too_many = packetcheck.analyse(_seq(g + [P.build_channel_gain(2, -12.0)]), spec)
    assert not too_many["expectations"][0]["ok"]
    wrong_last = packetcheck.analyse(_seq(g[::-1]), spec)
    wl = wrong_last["expectations"][0]
    assert not wl["ok"] and "last" in wl["detail"]
    other_ch = packetcheck.analyse(_seq([P.build_channel_gain(3, -1.0)] * 9), spec)
    assert not other_ch["expectations"][0]["ok"]  # no write for CH2 at all: last_db unmet


def test_session_opens_counts_the_open_packets():
    log = _seq([OPEN, *_reads(), OPEN, *_reads()])
    assert packetcheck.analyse(log, {"session_opens": {"min": 2}})["expectations"][0]["ok"]
    assert not packetcheck.analyse(log, {"session_opens": {"min": 3}})["expectations"][0]["ok"]
    assert not packetcheck.analyse(log, {"session_opens": {"max": 1}})["expectations"][0]["ok"]


def test_reads_after_open_requires_a_full_reread_after_every_open():
    full = [OPEN, *_reads(), OPEN, *_reads()]
    spec = {"reads_after_open": {"channels": list(range(11))}}
    assert packetcheck.analyse(_seq(full), spec)["expectations"][0]["ok"]
    short = [OPEN, *_reads(), OPEN, *_reads(0, 4), OPEN, *_reads()]
    res = packetcheck.analyse(_seq(short), spec)["expectations"][0]
    assert not res["ok"] and "open 2" in res["detail"]
    # the last open may be cut off by the end of the scenario when asked for
    cut = [OPEN, *_reads(), OPEN, *_reads(0, 4)]
    assert not packetcheck.analyse(_seq(cut), spec)["expectations"][0]["ok"]
    lenient = {"reads_after_open": {"channels": list(range(11)), "skip_last": True}}
    assert packetcheck.analyse(_seq(cut), lenient)["expectations"][0]["ok"]


def test_replayed_write_comes_after_a_reconnect_and_its_rereads():
    g = P.build_channel_gain(1, -10.0)
    spec = {"replayed": [{"cmd": "0x08", "selector": "0x03", "ch": 1, "db": -10.0}]}
    good = [OPEN, *_reads(), P.build_channel_gain(1, -5.0), OPEN, *_reads(), g]
    assert packetcheck.analyse(_seq(good), spec)["expectations"][0]["ok"]
    never = [OPEN, *_reads(), P.build_channel_gain(1, -5.0), OPEN, *_reads()]
    assert not packetcheck.analyse(_seq(never), spec)["expectations"][0]["ok"]
    before_reads = [OPEN, *_reads(), OPEN, g, *_reads()]
    res = packetcheck.analyse(_seq(before_reads), spec)["expectations"][0]
    assert not res["ok"]  # replay must wait for the progressive re-read
    first_session = [OPEN, *_reads(), g]
    assert not packetcheck.analyse(_seq(first_session), spec)["expectations"][0]["ok"]


# --- engine link log as the packet source (ble-sim scenarios have no shim traffic) ------------


def _linklog(pkts, opens_at=()):
    lines = []
    for i, p in enumerate(pkts):
        if i in opens_at:
            lines.append(f"12:00:{i:02d}.000 session open")
            continue
        n = int.from_bytes(p[2:4], "little") + 4
        lines.append(f"12:00:{i:02d}.100 > {bytes(p[:n]).hex()}")
        lines.append(f"12:00:{i:02d}.200 < e0a2…")
    lines.insert(1, "12:00:00.500 connection connecting")
    return "\n".join(lines) + "\n"


def test_parse_link_log_extracts_packets_and_session_opens():
    pkts = [OPEN, P.build_read_channel(0), P.build_read_channel(1), P.build_channel_gain(1, -10.0)]
    ents = packetcheck.parse_link_log(_linklog(pkts, opens_at={0}))
    got = [e["pkt"] for e in ents if e["kind"] == "packet"]
    assert len(got) == 4 and all(len(g) == 256 for g in got)
    assert got[1][:len(bytes(pkts[1]))] == bytes(pkts[1])
    assert got[0][2] == 0x05 and (got[0][6] | got[0][7] << 8) == 0x1103
    assert ents[1]["time_ms"] == 500 or ents[0]["time_ms"] is not None


def test_link_log_source_feeds_the_same_expectations():
    seq = [OPEN, *_reads(), P.build_channel_gain(1, -5.0),
           OPEN, *_reads(), P.build_channel_gain(1, -10.0)]
    opens = {0, 13}
    text = _linklog(seq, opens_at=opens)
    spec = {"source": "engine-link-log", "session_opens": {"min": 2},
            "reads_after_open": {"channels": list(range(11))},
            "replayed": [{"cmd": "0x08", "selector": "0x03", "ch": 1, "db": -10.0}]}
    res = packetcheck.analyse(text, spec)
    assert all(x["ok"] for x in res["expectations"]), res["expectations"]


def test_dump_regex_checks_a_value_text_of_a_dump_file(tmp_path):
    (tmp_path / "dump-a.json").write_text(
        json.dumps({"values": {"conn_stats": "Drops 4  Reconnects 4"}}))
    ok = packetcheck.exp_dump_regex(tmp_path, [
        {"dump": "dump-a.json", "id": "conn_stats", "pattern": r"^Drops [3-9]  Reconnects [3-9]$"}])
    assert ok["ok"], ok
    bad = packetcheck.exp_dump_regex(tmp_path, [
        {"dump": "dump-a.json", "id": "conn_stats", "pattern": r"^Drops 0"}])
    assert not bad["ok"] and "conn_stats" in bad["detail"]
    missing = packetcheck.exp_dump_regex(
        tmp_path, [{"dump": "nope.json", "id": "x", "pattern": "."}])
    assert not missing["ok"] and "missing" in missing["detail"]


def test_dump_regex_sections_match_the_json_text_of_a_field(tmp_path):
    (tmp_path / "d.json").write_text(json.dumps({
        "values": {}, "states": {"connect": "searching"},
        "items": {"device": [{"label": "USB (none found)", "disabled": True}]},
        "classes": {"conn_row_1": ["amp", "sel"]}, "hidden": ["conn_help"]}))
    ok = packetcheck.exp_dump_regex(tmp_path, [
        {"dump": "d.json", "section": "states", "id": "connect", "pattern": "^searching$"},
        {"dump": "d.json", "section": "items", "id": "device", "pattern": r'"disabled": true'},
        {"dump": "d.json", "section": "classes", "id": "conn_row_1", "pattern": r"amp.*sel"},
        {"dump": "d.json", "section": "hidden", "id": "-", "pattern": "conn_help"}])
    assert ok["ok"], ok
    bad = packetcheck.exp_dump_regex(tmp_path, [
        {"dump": "d.json", "section": "states", "id": "connect", "pattern": "^idle$"}])
    assert not bad["ok"]


def test_check_packets_runs_dump_regex_and_engine_link_log_source(tmp_path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "engine-link.log").write_text(_linklog([OPEN, *_reads()], opens_at={0}))
    (run / "dump-x.json").write_text(json.dumps({"values": {"conn_stats": "Drops 3"}}))
    (run / "summary.json").write_text(json.dumps({"scenario": "x", "result": "pass"}))
    expect = tmp_path / "e.json"
    expect.write_text(json.dumps({
        "source": "engine-link-log", "session_opens": {"min": 1},
        "dump_regex": [{"dump": "dump-x.json", "id": "conn_stats", "pattern": "^Drops 3$"}]}))
    assert check_packets.main([str(run), str(expect)]) == 0
