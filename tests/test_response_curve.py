"""Reference response-curve maths (the Rust and TS implementations are tested against it)."""

import math

import pytest

from octapro.protocol.response import (
    channel_response_db,
    crossover_response_db,
    peaking_response_db,
)

LR, BESSEL, BUTTER = 0, 1, 2
FS = 48000.0


def test_flat_eq_is_zero_db():
    bands = [(1000.0, 0.0, 1.0)] * 31
    out = channel_response_db(bands, None, None, [20, 100, 1000, 10000, 20000])
    assert all(abs(v) < 1e-9 for v in out)


def test_peaking_gain_at_centre_is_exact():
    (v,) = peaking_response_db(1000.0, 6.0, 1.0, [1000.0], FS)
    assert v == pytest.approx(6.0, abs=0.01)
    (v,) = peaking_response_db(1000.0, -9.0, 4.0, [1000.0], FS)
    assert v == pytest.approx(-9.0, abs=0.01)


def test_peaking_is_log_symmetric_about_centre():
    f0 = 1000.0
    for k in (1.5, 2.0, 4.0):
        lo, hi = peaking_response_db(f0, 6.0, 1.0, [f0 / k, f0 * k], FS)
        assert lo == pytest.approx(hi, abs=0.25)  # exact in the analog limit; bilinear warps


def test_peaking_matches_rbj_cookbook_formula():
    f0, g, q, f = 2500.0, 5.0, 2.0, 1800.0
    a = 10 ** (g / 40)
    w0 = 2 * math.pi * f0 / FS
    al = math.sin(w0) / (2 * q)
    b = (1 + al * a, -2 * math.cos(w0), 1 - al * a)
    d = (1 + al / a, -2 * math.cos(w0), 1 - al / a)
    w = 2 * math.pi * f / FS
    z = [complex(math.cos(-k * w), math.sin(-k * w)) for k in range(3)]
    num = abs(sum(c * zz for c, zz in zip(b, z, strict=True)))
    den = abs(sum(c * zz for c, zz in zip(d, z, strict=True)))
    expect = 20 * math.log10(num / den)
    (v,) = peaking_response_db(f0, g, q, [f], FS)
    assert v == pytest.approx(expect, abs=1e-9)


# Pinned values of the original app's drawing model (reference implementation from the EXE
# analysis, fc = 1000 Hz): (high_pass, type, slope, freq, dB). Pixel fit of the original: rms
# 0.06-0.14 dB, max 0.38 dB, so the port must agree with the reference within 0.01 dB.
ORIGINAL_MODEL = [
    (True, LR, 6, 1000.0, -1.9841),
    (True, LR, 6, 500.0, -6.1197),
    (True, LR, 6, 250.0, -15.1947),
    (True, LR, 48, 1000.0, -15.8725),
    (True, LR, 48, 500.0, -48.958),
    (True, LR, 48, 250.0, -121.5573),
    (True, BESSEL, 6, 1000.0, -1.4727),
    (True, BESSEL, 6, 500.0, -5.8548),
    (True, BESSEL, 6, 250.0, -15.161),
    (True, BESSEL, 48, 1000.0, -11.7814),
    (True, BESSEL, 48, 500.0, -46.8386),
    (True, BESSEL, 48, 250.0, -121.2878),
    (True, BUTTER, 6, 1000.0, -1.7852),
    (True, BUTTER, 6, 500.0, -6.0131),
    (True, BUTTER, 6, 250.0, -15.1807),
    (True, BUTTER, 48, 1000.0, -14.2813),
    (True, BUTTER, 48, 500.0, -48.1051),
    (True, BUTTER, 48, 250.0, -121.4454),
    (False, LR, 6, 1000.0, -1.8933),
    (False, LR, 6, 2000.0, -5.9236),
    (False, LR, 6, 4000.0, -14.6769),
    (False, LR, 48, 1000.0, -15.1467),
    (False, LR, 48, 2000.0, -47.3887),
    (False, LR, 48, 4000.0, -117.415),
    (False, BESSEL, 6, 1000.0, -1.3819),
    (False, BESSEL, 6, 2000.0, -5.6473),
    (False, BESSEL, 6, 4000.0, -14.6389),
    (False, BESSEL, 48, 1000.0, -11.0556),
    (False, BESSEL, 48, 2000.0, -45.1785),
    (False, BESSEL, 48, 4000.0, -117.1115),
    (False, BUTTER, 6, 1000.0, -1.6944),
    (False, BUTTER, 6, 2000.0, -5.8126),
    (False, BUTTER, 6, 4000.0, -14.6611),
    (False, BUTTER, 48, 1000.0, -13.5555),
    (False, BUTTER, 48, 2000.0, -46.5006),
    (False, BUTTER, 48, 4000.0, -117.2891),
]


@pytest.mark.parametrize("hp,kind,slope,f,db", ORIGINAL_MODEL)
def test_crossover_matches_the_originals_drawing_model(hp, kind, slope, f, db):
    (v,) = crossover_response_db(1000.0, slope, kind, hp, [f])
    assert v == pytest.approx(db, abs=0.01)


@pytest.mark.parametrize("kind,q", [(LR, 0.64), (BESSEL, 0.72), (BUTTER, 0.67)])
@pytest.mark.parametrize("slope", [6, 12, 24, 48])
@pytest.mark.parametrize("hp", [True, False])
def test_value_at_corner_is_slope_over_12_times_biquad_at_q(kind, q, slope, hp):
    # (slope/12) * 20 log10(Q), up to the corner snapping to a 512-point plot grid (<= 0.4 dB)
    (v,) = crossover_response_db(1000.0, slope, kind, hp, [1000.0])
    assert v == pytest.approx(slope / 12 * 20 * math.log10(q), abs=0.4)


@pytest.mark.parametrize("kind", [LR, BESSEL, BUTTER])
@pytest.mark.parametrize("hp", [True, False])
def test_slope_is_only_a_vertical_scale(kind, hp):
    f = [150.0, 400.0, 700.0, 1000.0, 1500.0, 3000.0, 6000.0]
    base = crossover_response_db(1000.0, 6, kind, hp, f)
    for slope in (12, 18, 24, 30, 36, 42, 48):
        got = crossover_response_db(1000.0, slope, kind, hp, f)
        for g, b in zip(got, base, strict=True):
            assert g == pytest.approx(b * slope / 6, abs=1e-9)


def test_types_differ_only_by_q_not_by_order():
    # LR 24 and LR 30 are the same shape (no odd-order Butterworth substitution)
    f = [500.0, 1000.0, 2000.0]
    lr24 = crossover_response_db(1000.0, 24, LR, False, f)
    lr30 = crossover_response_db(1000.0, 30, LR, False, f)
    assert lr30 == pytest.approx([v * 30 / 24 for v in lr24], abs=1e-9)
    # Bessel is the shallowest at the corner, Linkwitz-Riley the deepest (Q 0.72 > 0.67 > 0.64)
    (a,) = crossover_response_db(1000.0, 48, BESSEL, False, [1000.0])
    (b,) = crossover_response_db(1000.0, 48, BUTTER, False, [1000.0])
    (c,) = crossover_response_db(1000.0, 48, LR, False, [1000.0])
    assert a > b > c


def test_curve_ends_at_a_fixed_ratio_to_the_corner():
    # frequency mapping w/w0 = 1 + log10(f/fc)/0.7785: the high-pass is at its DC value from
    # 0.1665 fc down, the low-pass at its Nyquist value from 6 fc up (the curve is then flat)
    lo = crossover_response_db(1000.0, 24, LR, True, [10.6, 50.0, 150.0])
    assert lo[0] == pytest.approx(lo[1], abs=1e-6) == pytest.approx(lo[2], abs=1e-6)
    hi = crossover_response_db(1000.0, 24, LR, False, [7000.0, 15000.0, 28500.0])
    assert hi[0] == pytest.approx(hi[1], abs=1e-6) == pytest.approx(hi[2], abs=1e-6)
    (above,) = crossover_response_db(1000.0, 24, LR, True, [180.0])
    assert above > lo[0] + 1.0  # not flat yet just above 0.1665 fc


def test_off_is_drawn_flat():
    f = [20.0, 100.0, 1000.0, 20000.0]
    assert crossover_response_db(19.7, 48, LR, True, f) == [0.0] * 4
    assert crossover_response_db(19.6, 48, LR, True, f) == [0.0] * 4
    assert crossover_response_db(20600.0, 48, BUTTER, False, f) == [0.0] * 4
    assert any(v < -1 for v in crossover_response_db(20.0, 48, LR, True, f))
    assert any(v < -1 for v in crossover_response_db(20599.0, 48, LR, False, [20000.0, 28500.0]))


def test_channel_response_sums_bands_and_filters():
    bands = [(1000.0, 6.0, 1.0)] + [(1000.0, 0.0, 1.0)] * 30
    f = [1000.0, 50.0]
    out = channel_response_db(bands, (100.0, 24, BUTTER), (8000.0, 12, LR), f)
    (b,) = peaking_response_db(1000.0, 6.0, 1.0, [1000.0], FS)
    (h,) = crossover_response_db(100.0, 24, BUTTER, True, [1000.0])
    (lp,) = crossover_response_db(8000.0, 12, LR, False, [1000.0])
    assert out[0] == pytest.approx(b + h + lp, abs=1e-9)
    assert out[1] < -20  # well below the HPF corner


def test_band_edits_move_the_curve_but_a_deep_highpass_hides_them():
    """CH1 of the emulated amp: HPF 4 kHz LR24, bands 23-25 negative (screenshots, 2026-12-11).

    At 250 Hz the high-pass puts the curve far below -12 dB, so a +3 dB band there changes the
    curve by exactly 3 dB but off the plot; at 4 kHz the corner (about -7.9 dB in the original's
    drawing model: 2 x 20 log10 0.64, snapped to the plot grid) plus the bands near 4 kHz
    (about -3.3 dB) give about -11.2 dB.
    """
    from octapro.protocol.response import channel_response_db

    bands = [(3150.0, -0.6, 1.0), (4000.0, -2.1, 1.0), (5000.0, -1.0, 1.0)]
    hpf = (4000.0, 24, 0)
    base = channel_response_db(bands, hpf, None, [250.0, 4000.0])
    bump = channel_response_db([*bands, (250.0, 2.9, 1.0)], hpf, None, [250.0, 4000.0])
    assert base[0] < -40.0
    assert bump[0] - base[0] == pytest.approx(2.9, abs=0.2)
    assert base[1] == pytest.approx(-11.16, abs=0.1)
