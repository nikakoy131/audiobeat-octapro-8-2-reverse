//! Response-curve maths and graph axis mapping shared by the native prototype.
//!
//! The curve code is a port of `octapro.protocol.response` (tested against its golden file);
//! the axis mapping follows `app/shared/layout.json`.

use serde_json::Value;
use std::f64::consts::PI;

pub const FS_DEFAULT: f64 = 48_000.0;
pub const LINKWITZ_RILEY: u8 = 0;
pub const BESSEL: u8 = 1;
pub const BUTTERWORTH: u8 = 2;

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Band {
    pub freq_hz: f64,
    pub gain_db: f64,
    pub q: f64,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Crossover {
    pub freq_hz: f64,
    pub slope_db_oct: u32,
    pub kind: u8,
}

pub fn peaking_response_db(band: Band, freqs: &[f64], fs: f64) -> Vec<f64> {
    let a = 10f64.powf(band.gain_db / 40.0);
    let w0 = 2.0 * PI * band.freq_hz / fs;
    let alpha = w0.sin() / (2.0 * band.q);
    let cw = w0.cos();
    let b = [1.0 + alpha * a, -2.0 * cw, 1.0 - alpha * a];
    let d = [1.0 + alpha / a, -2.0 * cw, 1.0 - alpha / a];
    freqs
        .iter()
        .map(|f| {
            let w = 2.0 * PI * f / fs;
            let (c1, s1) = (w.cos(), -w.sin());
            let (c2, s2) = ((2.0 * w).cos(), -(2.0 * w).sin());
            let mag = |k: [f64; 3]| {
                let re = k[0] + k[1] * c1 + k[2] * c2;
                let im = k[1] * s1 + k[2] * s2;
                re.hypot(im)
            };
            20.0 * (mag(b) / mag(d)).log10()
        })
        .collect()
}

fn factorial(n: u32) -> f64 {
    (1..=n).map(f64::from).product()
}

fn bessel_coeffs(n: u32) -> Vec<f64> {
    (0..=n)
        .map(|k| {
            factorial(2 * n - k) / (2f64.powi((n - k) as i32) * factorial(k) * factorial(n - k))
        })
        .collect()
}

fn bessel_mag2(n: u32, x: f64, c: &[f64]) -> f64 {
    let (mut re, mut im) = (0.0, 0.0);
    for (k, ck) in c.iter().enumerate().take(n as usize + 1) {
        let t = ck * x.powi(k as i32);
        match k % 4 {
            0 => re += t,
            1 => im += t,
            2 => re -= t,
            _ => im -= t,
        }
    }
    re * re + im * im
}

fn bessel_x3db(n: u32) -> f64 {
    let c = bessel_coeffs(n);
    let target = 2.0 * c[0] * c[0];
    let (mut lo, mut hi) = (0.0, 1.0);
    while bessel_mag2(n, hi, &c) < target {
        hi *= 2.0;
    }
    for _ in 0..80 {
        let mid = (lo + hi) / 2.0;
        if bessel_mag2(n, mid, &c) < target {
            lo = mid;
        } else {
            hi = mid;
        }
    }
    (lo + hi) / 2.0
}

fn lowpass_ratio_db(ratio: f64, order: u32, kind: u8) -> f64 {
    if kind == BESSEL {
        let c = bessel_coeffs(order);
        let x = ratio * bessel_x3db(order);
        return 10.0 * (c[0] * c[0] / bessel_mag2(order, x, &c)).log10();
    }
    if kind == LINKWITZ_RILEY && order.is_multiple_of(2) {
        return -10.0 * ((1.0 + ratio.powi(order as i32)).powi(2)).log10();
    }
    -10.0 * (1.0 + ratio.powi(2 * order as i32)).log10()
}

pub fn crossover_response_db(xo: Crossover, high_pass: bool, freqs: &[f64]) -> Vec<f64> {
    let order = ((f64::from(xo.slope_db_oct) / 6.0).round() as u32).max(1);
    freqs
        .iter()
        .map(|f| {
            let r = f / xo.freq_hz;
            let r = if high_pass { 1.0 / r } else { r };
            lowpass_ratio_db(r, order, xo.kind)
        })
        .collect()
}

pub fn channel_response_db(
    bands: &[Band],
    hpf: Option<Crossover>,
    lpf: Option<Crossover>,
    freqs: &[f64],
    fs: f64,
) -> Vec<f64> {
    let mut total = vec![0.0; freqs.len()];
    for b in bands.iter().filter(|b| b.gain_db != 0.0) {
        for (t, v) in total.iter_mut().zip(peaking_response_db(*b, freqs, fs)) {
            *t += v;
        }
    }
    for (xo, high) in [(hpf, true), (lpf, false)] {
        if let Some(xo) = xo {
            for (t, v) in total.iter_mut().zip(crossover_response_db(xo, high, freqs)) {
                *t += v;
            }
        }
    }
    total
}

/// Frequency/gain <-> plot coordinates (window pixels), from `layout.json`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Axis {
    pub x0: f64,
    pub y0: f64,
    pub w: f64,
    pub h: f64,
    pub freq_min: f64,
    pub freq_max: f64,
    pub param_min: f64,
    pub param_max: f64,
    pub gain_max: f64,
    pub gain_min: f64,
}

impl Axis {
    pub fn from_layout(l: &Value) -> Option<Self> {
        let (p, a) = (&l["plot"], &l["axis"]);
        Some(Self {
            x0: p["x0"].as_f64()?,
            y0: p["y0"].as_f64()?,
            w: p["w"].as_f64()?,
            h: p["h"].as_f64()?,
            freq_min: a["freq_min_hz"].as_f64()?,
            freq_max: a["freq_max_hz"].as_f64()?,
            param_min: a["param_min_hz"].as_f64()?,
            param_max: a["param_max_hz"].as_f64()?,
            gain_max: a["gain_max_db"].as_f64()?,
            gain_min: a["gain_min_db"].as_f64()?,
        })
    }

    pub fn freq_to_x(&self, f: f64) -> f64 {
        self.x0 + self.w * (f / self.freq_min).log10() / (self.freq_max / self.freq_min).log10()
    }

    pub fn x_to_freq(&self, x: f64) -> f64 {
        self.freq_min * (self.freq_max / self.freq_min).powf((x - self.x0) / self.w)
    }

    pub fn gain_to_y(&self, g: f64) -> f64 {
        self.y0 + self.h * (self.gain_max - g) / (self.gain_max - self.gain_min)
    }

    pub fn y_to_gain(&self, y: f64) -> f64 {
        self.gain_max - (self.gain_max - self.gain_min) * (y - self.y0) / self.h
    }

    pub fn clamp_freq(&self, f: f64) -> f64 {
        f.clamp(self.param_min, self.param_max)
    }
}
