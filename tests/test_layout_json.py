"""Offline checks of app/shared/layout.json version 3 (contracts/mixer-ui.md)."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
L = json.loads((ROOT / "app" / "shared" / "layout.json").read_text())

BASE_IDS = (
    "logo status route connect device hi_ind hi_label hi_select lo_ind lo_label lo_select "
    "option bridge save call eq_panel plot ch_list_1 ch_list_10 peq num_1 num_31 q_1 q_31 "
    "gain_1 gain_31 freq_1 freq_31 pass rst slider_1 slider_31 hpf_panel lpf_panel hpf_type "
    "hpf_freq_slider hpf_freq_box hpf_slope hpf_type_prev hpf_type_next lpf_type "
    "lpf_freq_slider lpf_freq_box lpf_slope lpf_type_prev lpf_type_next strip_panel "
    "main_label main_fader main_mute main_box link_label car_panel unit_ms unit_cm unit_in car"
).split()
STRIP = "ch_btn spk fader mute solo gain_box phase link".split()


def inside(r):
    return r["x"] >= 0 and r["y"] >= 0 and r["x"] + r["w"] <= 1200 and r["y"] + r["h"] <= 700


def test_version_and_window():
    assert L["version"] == 3
    assert L["window"] == {"w": 1200, "h": 700}


def test_every_contract_id_present_with_ours_and_ref_inside_window():
    ids = list(BASE_IDS)
    ids += [f"{s}_{n}" for s in STRIP for n in (1, 10)]
    ids += [f"{s}_{k}" for s in ("marker", "delay") for k in range(1, 11)]
    for i in ids:
        e = L["elements"][i]
        assert inside(e), i
        assert inside(e["ref"]), i


def test_repeat_pitches():
    assert {k: L["repeat"][k] for k in ("strip_pitch", "eq_col_pitch", "ch_list_pitch")} == {
        "strip_pitch": 88, "eq_col_pitch": 31, "ch_list_pitch": 16}
    el = L["elements"]
    assert el["ch_btn_10"]["x"] - el["ch_btn_1"]["x"] == 9 * 88
    assert el["slider_31"]["x"] - el["slider_1"]["x"] == 30 * 31
    assert el["ch_list_10"]["y"] - el["ch_list_1"]["y"] == 9 * 16


def test_deliberate_differences_have_reasons():
    d = L["deliberate_differences"]
    assert 0 < len(d) <= 16
    for e in d:
        assert e["reason"].strip() and e["id"] in L["elements"]


def test_car_markers_ten_distinct_channels():
    m = L["car"]["markers"]
    assert sorted(x["ch"] for x in m) == list(range(1, 11))
    assert len({x["k"] for x in m}) == 10
    assert L["car"]["cm_per_ms"] == 34.0 and L["car"]["inch_per_ms"] > 0


def test_fidelity_and_colors():
    assert L["fidelity"]["default_tol"] == 4
    assert len(L["colors"]["ch_colors"]) == 10
    assert L["fidelity"]["ref_offset"] == {"x": 200, "y": 150}


# --- feature 003: dialogs, menus and the route matrix (contracts/dialogs-ui.md) ---------------

NEW_BASELINES = ("route option_menu language sensitivity noise_gate fw_version sw_version bridge "
                 "save load eq_reset").split()
DIALOGS = "sensitivity noise_gate fw_version sw_version bridge save load eq_reset".split()
DIALOG_IDS = (
    "route_panel rt_hdr_1 rt_hdr_14 rt_row_1 rt_row_10 rt_cell_1_1 rt_cell_10_14 rt_rst "
    "opt_menu opt_lang_menu sens_box_1 sens_box_3 ng_onoff ng_field ng_get ng_set fw_text "
    "sw_text br_box br_ok br_cancel ps_m1 ps_m6 ps_export ps_import rst_all rst_current rst_cancel"
).split() + [f"opt_item_{i}" for i in range(1, 7)] + [f"opt_lang_{i}" for i in (1, 2)] + [
    f"dlg_{k}{s}" for k in DIALOGS for s in ("", "_title", "_close")]


def test_dialog_and_matrix_ids_inside_window_with_baselines():
    for i in DIALOG_IDS:
        e = L["elements"][i]
        if not i.startswith("opt_lang"):  # the original's sub-menu leaves the window
            assert inside(e["ref"]), i
        assert inside(e), i
        assert e["baselines"] and set(e["baselines"]) <= set(NEW_BASELINES) | {"connected",
                                                                                 "disconnected"}, i


def test_matrix_pitch_and_geometry():
    assert L["repeat"]["rt_col_pitch"] == 78 and L["repeat"]["rt_row_pitch"] == 34
    el = L["elements"]
    assert el["rt_cell_1_1"]["ref"]["x"] + 13 * 78 == el["rt_cell_10_14"]["ref"]["x"]
    assert el["rt_cell_1_1"]["ref"]["y"] + 9 * 34 == el["rt_cell_10_14"]["ref"]["y"]
    assert el["rt_hdr_1"]["ref"]["x"] + 13 * 78 == el["rt_hdr_14"]["ref"]["x"]
    assert el["rt_row_1"]["ref"]["y"] + 9 * 34 == el["rt_row_10"]["ref"]["y"]


def test_new_baselines_and_regions():
    f = L["fidelity"]
    for b in NEW_BASELINES:
        assert b in f["baselines"] and f["baselines"][b].endswith(".png"), b
        regs = f["regions"][b]
        assert regs, b
        for rect in regs.values():
            assert len(rect) == 4 and inside(dict(zip("xywh", rect, strict=True))), (b, rect)


def test_route_flags_and_new_deliberate_differences():
    r = L["route"]
    assert set(r["in_bank"]) == {"high_level", "low_level", "optical", "usb_audio"}
    assert set(r["in_bank"].values()) <= {"HL", "LL"}
    assert r["rst"] in ("inactive", "rows")
    new = [d for d in L["deliberate_differences"] if d["id"] in DIALOG_IDS]
    assert len(new) <= 6
    for d in new:
        assert d["reason"].strip()
