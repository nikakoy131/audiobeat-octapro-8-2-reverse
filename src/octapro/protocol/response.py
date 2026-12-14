"""Magnitude response of a channel: 31 peaking EQ bands plus the high/low-pass crossovers.

Reference implementation for drawing the EQ graph. The Rust (`eq-math`) and TypeScript
(`eq-math.ts`) ports are tested against golden values generated from this module
(`scripts/gen_eq_golden.py`).

Assumptions (not protocol facts): the DSP runs at 48 kHz and each EQ band is an RBJ-cookbook
peaking biquad. The HPF/LPF curves follow the ORIGINAL vendor app's drawing model (see below),
which is not the amp's real DSP response.
"""

import bisect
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


# --- HPF/LPF: the original app's DRAWING model -------------------------------------------------
# Found by disassembling the vendor EXE (curve code, v1.0.7) and confirmed against pixel samples
# of its graph (rms 0.06-0.14 dB at 1 kHz). It is how the original DRAWS a crossover, not the
# amp's real DSP response: the HPF/LPF packets were verified byte-identical to the original's for
# all 96 slope/type/freq combinations, so only the drawing differs from a true filter.
#
# * each filter is one RBJ biquad designed at a FIXED corner w0 = pi/2, with a Q that depends on
#   the filter type only (the slope does not change the shape);
# * plotted dB = (slope / 12) * biquad dB;
# * the biquad is evaluated on a 513-point template whose index maps LINEARLY to digital
#   frequency (k = 256 + (i - 256) * 256 / 116, clamped to DC and Nyquist), then shifted so that
#   template index 256 (the corner) lands on the first plot point with freq >= fc. The net map is
#   w/w0 = 1 + log10(f/fc) / 0.7785: the high-pass reaches its DC value at 0.1665 fc, the
#   low-pass its Nyquist value at 6 fc, and the curve is flat beyond;
# * the plot is a 512-point log grid over 10.6 Hz .. 28.5 kHz, drawn as a polyline through it;
# * OFF (HPF <= 19.7 Hz, LPF >= 20600 Hz) is drawn flat.

PLOT_F_MIN, PLOT_F_MAX, PLOT_POINTS = 10.6, 28500.0, 512
HPF_OFF_MAX_HZ, LPF_OFF_MIN_HZ = 19.7, 20600.0
# Q by type code (immediates in the original; not the textbook 0.7071 / 0.5 / 0.5774)
TYPE_Q = {LINKWITZ_RILEY: 0.64, BESSEL: 0.72, BUTTERWORTH: 0.67}
_TEMPLATE_CENTRE, _TEMPLATE_HALF = 256, 116
_PHI_DC, _PHI_NYQUIST = 3.764943479771468e-05, 3.9999623505652027

_PLOT_GRID = [
    PLOT_F_MIN * (PLOT_F_MAX / PLOT_F_MIN) ** (i / (PLOT_POINTS - 1)) for i in range(PLOT_POINTS)
]
_LOG_GRID = [math.log(f) for f in _PLOT_GRID]
_TEMPLATES: dict[tuple[int, bool], list[float]] = {}


def _template(kind: int, high_pass: bool) -> list[float]:
    """Biquad dB over the 513-point template (index 256 = corner), before the slope scale."""
    key = (kind, high_pass)
    if key not in _TEMPLATES:
        q = TYPE_Q.get(kind, TYPE_Q[BUTTERWORTH])
        al = 1 / (2 * q)
        b = (0.5, -1.0, 0.5) if high_pass else (0.5, 1.0, 0.5)
        a = (1 + al, 0.0, 1 - al)

        def mag(c: tuple[float, float, float], phi: float) -> float:
            return (
                (c[0] + c[1] + c[2]) ** 2
                - (c[0] * c[1] + 4 * c[0] * c[2] + c[1] * c[2]) * phi
                + c[0] * c[2] * phi * phi
            )

        out = []
        for i in range(2 * _TEMPLATE_CENTRE + 1):
            if i <= _TEMPLATE_CENTRE:
                k = (i - 140) / _TEMPLATE_HALF * 256
            else:
                k = 256 + (i - _TEMPLATE_CENTRE) / _TEMPLATE_HALF * 256
            if k < 0:
                phi = _PHI_DC
            elif k > 512:
                phi = _PHI_NYQUIST
            else:
                phi = 4 * math.sin(math.pi * k / 1024) ** 2
            out.append(10 * math.log10(max(mag(b, phi), 1e-30)) - 10 * math.log10(mag(a, phi)))
        _TEMPLATES[key] = out
    return _TEMPLATES[key]


def crossover_response_db(
    freq_hz: float, slope_db_oct: int, kind: int, high_pass: bool, freqs: Iterable[float]
) -> list[float]:
    """Magnitude (dB) the original app draws for one HPF/LPF at the given frequencies."""
    if (freq_hz <= HPF_OFF_MAX_HZ) if high_pass else (freq_hz >= LPF_OFF_MIN_HZ):
        return [0.0 for _ in freqs]
    tmpl = _template(kind, high_pass)
    edi = bisect.bisect_left(_PLOT_GRID, freq_hz)  # first plot point with freq >= fc
    scale = slope_db_oct / 12
    plot = [
        tmpl[min(max(_TEMPLATE_CENTRE + j - edi, 0), 2 * _TEMPLATE_CENTRE - 1)] * scale
        for j in range(PLOT_POINTS)
    ]
    out = []
    for f in freqs:
        if f <= _PLOT_GRID[0]:
            out.append(plot[0])
        elif f >= _PLOT_GRID[-1]:
            out.append(plot[-1])
        else:
            lf = math.log(f)
            j = min(bisect.bisect_right(_LOG_GRID, lf) - 1, PLOT_POINTS - 2)
            t = (lf - _LOG_GRID[j]) / (_LOG_GRID[j + 1] - _LOG_GRID[j])
            out.append(plot[j] + (plot[j + 1] - plot[j]) * t)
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
