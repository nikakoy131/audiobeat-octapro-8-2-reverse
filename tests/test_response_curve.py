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


@pytest.mark.parametrize("kind,db", [(BUTTER, -3.0103), (BESSEL, -3.0103), (LR, -6.0206)])
@pytest.mark.parametrize("slope", [12, 24, 48])
@pytest.mark.parametrize("hp", [True, False])
def test_crossover_attenuation_at_fc(kind, db, slope, hp):
    (v,) = crossover_response_db(1000.0, slope, kind, hp, [1000.0])
    assert v == pytest.approx(db, abs=0.01)


@pytest.mark.parametrize("slope", [6, 12, 24, 36, 48])
@pytest.mark.parametrize("kind", [LR, BESSEL, BUTTER])
def test_asymptotic_slope(slope, kind):
    # odd-order LR (slope 6, 18, 30, ...) is drawn as Butterworth: same asymptote
    lo1, lo2 = crossover_response_db(1000.0, slope, kind, False, [16000.0, 32000.0])
    assert lo1 - lo2 == pytest.approx(slope, abs=0.6)
    h1, h2 = crossover_response_db(1000.0, slope, kind, True, [62.5, 31.25])
    assert h1 - h2 == pytest.approx(slope, abs=0.6)


def test_odd_order_lr_is_butterworth():
    f = [300.0, 1000.0, 2500.0]
    assert crossover_response_db(1000.0, 18, LR, False, f) == crossover_response_db(
        1000.0, 18, BUTTER, False, f
    )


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
    curve by exactly 3 dB but off the plot; at 4 kHz the corner (-6 dB) plus band 24 (-2.1 dB)
    gives about -9 dB.
    """
    from octapro.protocol.response import channel_response_db

    bands = [(3150.0, -0.6, 1.0), (4000.0, -2.1, 1.0), (5000.0, -1.0, 1.0)]
    hpf = (4000.0, 24, 0)
    base = channel_response_db(bands, hpf, None, [250.0, 4000.0])
    bump = channel_response_db([*bands, (250.0, 2.9, 1.0)], hpf, None, [250.0, 4000.0])
    assert base[0] < -40.0
    assert bump[0] - base[0] == pytest.approx(2.9, abs=0.2)
    assert base[1] == pytest.approx(-9.4, abs=0.3)
