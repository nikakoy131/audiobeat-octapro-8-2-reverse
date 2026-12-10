"""Magnitude response of a channel: 31 peaking EQ bands plus the high/low-pass crossovers.

Reference implementation for drawing the EQ graph. The Rust (`eq-math`) and TypeScript
(`eq-math.ts`) ports are tested against golden values generated from this module
(`scripts/gen_eq_golden.py`).

Assumptions (not protocol facts): the DSP runs at 48 kHz, each EQ band is an RBJ-cookbook
peaking biquad, and an odd-order Linkwitz-Riley is drawn as a Butterworth of the same order
(the device's exact behaviour is unverified).
"""

import math
from collections.abc import Iterable, Sequence

FS_DEFAULT = 48000.0

# filter type codes (match the protocol byte): 0 Linkwitz-Riley, 1 Bessel, 2 Butterworth
LINKWITZ_RILEY, BESSEL, BUTTERWORTH = 0, 1, 2

Band = tuple[float, float, float]  # (freq_hz, gain_db, q)
Crossover = tuple[float, int, int]  # (freq_hz, slope_db_oct, type_code)


def peaking_response_db(
    freq_hz: float, gain_db: float, q: float, freqs: Iterable[float], fs: float = FS_DEFAULT
) -> list[float]:
    a = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * freq_hz / fs
    alpha = math.sin(w0) / (2 * q)
    cw = math.cos(w0)
    b = (1 + alpha * a, -2 * cw, 1 - alpha * a)
    d = (1 + alpha / a, -2 * cw, 1 - alpha / a)
    out = []
    for f in freqs:
        w = 2 * math.pi * f / fs
        z1 = complex(math.cos(w), -math.sin(w))
        z2 = z1 * z1
        num = abs(b[0] + b[1] * z1 + b[2] * z2)
        den = abs(d[0] + d[1] * z1 + d[2] * z2)
        out.append(20 * math.log10(num / den))
    return out


def _bessel_coeffs(n: int) -> list[float]:
    """Coefficients c_k of the reverse Bessel polynomial theta_n(s) = sum c_k s^k."""
    f = math.factorial
    return [f(2 * n - k) / (2 ** (n - k) * f(k) * f(n - k)) for k in range(n + 1)]


def _bessel_mag2(n: int, x: float, c: list[float]) -> float:
    """|theta_n(j x)|^2."""
    re = sum(c[k] * x**k * (1, 0, -1, 0)[k % 4] for k in range(0, n + 1, 2))
    im = sum(c[k] * x**k * (0, 1, 0, -1)[k % 4] for k in range(1, n + 1, 2))
    return re * re + im * im


_BESSEL_X3DB: dict[int, float] = {}


def _bessel_x3db(n: int) -> float:
    """Normalised frequency at which the order-n Bessel low-pass is 3.0103 dB down."""
    if n not in _BESSEL_X3DB:
        c = _bessel_coeffs(n)
        target = 2 * c[0] ** 2
        lo, hi = 0.0, 1.0
        while _bessel_mag2(n, hi, c) < target:
            hi *= 2
        for _ in range(80):
            mid = (lo + hi) / 2
            if _bessel_mag2(n, mid, c) < target:
                lo = mid
            else:
                hi = mid
        _BESSEL_X3DB[n] = (lo + hi) / 2
    return _BESSEL_X3DB[n]


def _lowpass_ratio_db(ratio: float, order: int, kind: int) -> float:
    """Low-pass magnitude (dB) at f/fc = ratio."""
    if kind == BESSEL:
        c = _bessel_coeffs(order)
        x = ratio * _bessel_x3db(order)
        return 10 * math.log10(c[0] ** 2 / _bessel_mag2(order, x, c))
    if kind == LINKWITZ_RILEY and order % 2 == 0:
        # squared Butterworth of half the order
        return -10 * math.log10((1 + ratio ** order) ** 2)
    return -10 * math.log10(1 + ratio ** (2 * order))  # Butterworth (also odd-order LR)


def crossover_response_db(
    freq_hz: float, slope_db_oct: int, kind: int, high_pass: bool, freqs: Iterable[float]
) -> list[float]:
    order = max(1, round(slope_db_oct / 6))
    out = []
    for f in freqs:
        ratio = f / freq_hz
        if high_pass:
            ratio = 1.0 / ratio if ratio > 0 else math.inf
        out.append(_lowpass_ratio_db(ratio, order, kind))
    return out


def channel_response_db(
    bands: Sequence[Band],
    hpf: Crossover | None,
    lpf: Crossover | None,
    freqs: Sequence[float],
    fs: float = FS_DEFAULT,
) -> list[float]:
    total = [0.0] * len(freqs)
    for f0, gain, q in bands:
        if gain == 0.0:
            continue
        for i, v in enumerate(peaking_response_db(f0, gain, q, freqs, fs)):
            total[i] += v
    for xo, high in ((hpf, True), (lpf, False)):
        if xo is not None:
            for i, v in enumerate(crossover_response_db(xo[0], xo[1], xo[2], high, freqs)):
                total[i] += v
    return total
