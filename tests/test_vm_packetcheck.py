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
