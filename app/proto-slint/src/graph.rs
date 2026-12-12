//! Graph logic of prototype B: value rules (mirror of `app/tauri/src/eq-graph.ts`), pointer
//! hit-testing, and the path/marker data handed to the Slint UI. No Slint types here.

use eq_math::{channel_response_db, Axis, Band, Crossover};

pub const GAIN_MIN: f64 = -12.0;
pub const GAIN_MAX: f64 = 12.0;
pub const FREQ_MIN: f64 = 20.0;
pub const FREQ_MAX: f64 = 20600.0;
pub const Q_MIN: f64 = 0.4;
pub const Q_MAX: f64 = 20.0;
pub const HIT_RADIUS: f64 = 10.0;
pub const MOVE_THRESHOLD_PX: f64 = 3.0;

/// One EQ band as drawn and edited (band number 1..=31).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct EqBand {
    pub band: u8,
    pub freq_hz: f64,
    pub gain_db: f64,
    pub q: f64,
}

pub fn snap01(v: f64) -> f64 {
    (v * 10.0).round() / 10.0
}

pub fn clamp_gain(g: f64) -> f64 {
    g.clamp(GAIN_MIN, GAIN_MAX)
}
pub fn clamp_freq(f: f64) -> f64 {
    f.clamp(FREQ_MIN, FREQ_MAX)
}
pub fn clamp_q(q: f64) -> f64 {
    q.clamp(Q_MIN, Q_MAX)
}

/// Band under the pointer; the highest band number wins when markers overlap.
pub fn hit_test(bands: &[EqBand], x: f64, y: f64, ax: &Axis) -> Option<u8> {
    bands
        .iter()
        .filter(|b| (ax.freq_to_x(b.freq_hz) - x).hypot(ax.gain_to_y(b.gain_db) - y) <= HIT_RADIUS)
        .map(|b| b.band)
        .max()
}

/// Frequency (1 Hz) and gain (0.1 dB) for a pointer position.
pub fn drag_to(x: f64, y: f64, ax: &Axis) -> (f64, f64) {
    (
        clamp_freq(ax.x_to_freq(x).round()),
        clamp_gain(snap01(ax.y_to_gain(y))),
    )
}

/// `direction < 0` = wheel up = Q x 1.1; otherwise Q / 1.1.
pub fn wheel_q(q: f64, direction: f64) -> f64 {
    let next = if direction < 0.0 { q * 1.1 } else { q / 1.1 };
    clamp_q(snap01(next))
}

pub fn arrow_step(b: EqBand, key: &str) -> EqBand {
    let mut r = b;
    let step = 2f64.powf(1.0 / 24.0);
    match key {
        "up" => r.gain_db = clamp_gain(snap01(b.gain_db + 0.1)),
        "down" => r.gain_db = clamp_gain(snap01(b.gain_db - 0.1)),
        "right" => r.freq_hz = clamp_freq((b.freq_hz * step).round()),
        "left" => r.freq_hz = clamp_freq((b.freq_hz / step).round()),
        "pageup" => r.q = clamp_q(snap01(b.q + 0.1)),
        "pagedown" => r.q = clamp_q(snap01(b.q - 0.1)),
        _ => {}
    }
    r
}

/// Typed readout value, clamped and quantised; `None` for junk.
pub fn parse_field(kind: &str, text: &str) -> Option<f64> {
    let v: f64 = text.trim().parse().ok().filter(|v: &f64| v.is_finite())?;
    Some(match kind {
        "gain" => clamp_gain(snap01(v)),
        "freq" => clamp_freq(v.round()),
        "q" => clamp_q(snap01(v)),
        "band" => v.round().clamp(1.0, 31.0),
        _ => return None,
    })
}

/// Previous/next band with wraparound 31 -> 1.
pub fn next_band(band: u8, dir: i8) -> u8 {
    ((i32::from(band) - 1 + i32::from(dir) + 31) % 31 + 1) as u8
}

/// Pointer-down to pointer-up bookkeeping; a click that never moved writes nothing.
#[derive(Debug, Clone, Copy)]
pub struct Drag {
    pub band: u8,
    sx: f64,
    sy: f64,
    pub moved: bool,
}

impl Drag {
    pub fn new(band: u8, x: f64, y: f64) -> Self {
        Self {
            band,
            sx: x,
            sy: y,
            moved: false,
        }
    }
    pub fn update(&mut self, x: f64, y: f64) {
        if (x - self.sx).hypot(y - self.sy) >= MOVE_THRESHOLD_PX {
            self.moved = true;
        }
    }
}

// --- drawing data ---------------------------------------------------------------------------

pub fn log_freqs(axis_min: f64, axis_max: f64, n: usize) -> Vec<f64> {
    (0..n)
        .map(|i| axis_min * (axis_max / axis_min).powf(i as f64 / (n - 1) as f64))
        .collect()
}

fn fmt(v: f64) -> String {
    format!("{v:.2}")
}

/// SVG path of the summed curve in window coordinates, clipped to the plot rectangle.
pub fn curve_commands(
    bands: &[EqBand],
    hpf: Option<Crossover>,
    lpf: Option<Crossover>,
    ax: &Axis,
    freqs: &[f64],
) -> String {
    let eq: Vec<Band> = bands
        .iter()
        .map(|b| Band {
            freq_hz: b.freq_hz,
            gain_db: b.gain_db,
            q: b.q,
        })
        .collect();
    let resp = channel_response_db(&eq, hpf, lpf, freqs, eq_math::FS_DEFAULT);
    // Points outside the plot are left out (the path restarts on re-entry), like the canvas
    // clip of prototype A; clamping them would draw a misleading line along the plot edge.
    let mut s = String::new();
    let mut pen_down = false;
    for (f, r) in freqs.iter().zip(resp) {
        let y = ax.gain_to_y(r);
        if y < ax.y0 || y > ax.y0 + ax.h {
            pen_down = false;
            continue;
        }
        s.push_str(&format!(
            "{} {} {} ",
            if pen_down { "L" } else { "M" },
            fmt(ax.freq_to_x(*f)),
            fmt(y)
        ));
        pen_down = true;
    }
    s
}

/// Vertical lines at the grid frequencies and horizontal lines every `gain_step` dB (the 0 dB
/// line is returned separately so it can be drawn in its own colour).
pub fn grid_commands(ax: &Axis, grid_freqs: &[f64], gain_step: f64) -> (String, String) {
    let mut s = String::new();
    for f in grid_freqs {
        let x = ax.freq_to_x(*f).round() + 0.5;
        s.push_str(&format!(
            "M {} {} L {} {} ",
            fmt(x),
            fmt(ax.y0),
            fmt(x),
            fmt(ax.y0 + ax.h)
        ));
    }
    let mut zero = String::new();
    let mut g = ax.gain_max;
    while g >= ax.gain_min - 1e-9 {
        let y = ax.gain_to_y(g).round() + 0.5;
        let line = format!(
            "M {} {} L {} {} ",
            fmt(ax.x0),
            fmt(y),
            fmt(ax.x0 + ax.w),
            fmt(y)
        );
        if g.abs() < 1e-9 {
            zero = line;
        } else {
            s.push_str(&line);
        }
        g -= gain_step;
    }
    (s, zero)
}

/// Two outward-pointing triangles 14 px left and right of the selected marker.
pub fn q_handle_commands(x: f64, y: f64, offset: f64) -> String {
    let mut s = String::new();
    for dir in [-1.0, 1.0] {
        s.push_str(&format!(
            "M {} {} L {} {} L {} {} Z ",
            fmt(x + dir * (offset + 6.0)),
            fmt(y),
            fmt(x + dir * (offset - 2.0)),
            fmt(y - 6.0),
            fmt(x + dir * (offset - 2.0)),
            fmt(y + 6.0)
        ));
    }
    s
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::layout::Layout;

    fn axis() -> Axis {
        Axis::from_layout(&Layout::load().doc).unwrap()
    }

    fn band(n: u8, f: f64, g: f64) -> EqBand {
        EqBand {
            band: n,
            freq_hz: f,
            gain_db: g,
            q: 1.0,
        }
    }

    #[test]
    fn hit_radius_and_overlap() {
        let ax = axis();
        let bands = [
            band(3, 1000.0, 0.0),
            band(7, 1000.0, 0.0),
            band(9, 5000.0, 6.0),
        ];
        let (x, y) = (ax.freq_to_x(5000.0), ax.gain_to_y(6.0));
        assert_eq!(hit_test(&bands, x + 6.0, y + 6.0, &ax), Some(9));
        assert_eq!(hit_test(&bands, x + 8.0, y + 8.0, &ax), None);
        assert_eq!(
            hit_test(&bands, ax.freq_to_x(1000.0), ax.gain_to_y(0.0), &ax),
            Some(7)
        );
    }

    #[test]
    fn drag_snaps_and_clamps() {
        let ax = axis();
        assert_eq!(
            drag_to(ax.freq_to_x(1000.0), ax.gain_to_y(3.04), &ax).1,
            3.0
        );
        assert_eq!(drag_to(500.0, ax.gain_to_y(-4.46), &ax).1, -4.5);
        assert_eq!(drag_to(500.0, -100.0, &ax).1, 12.0);
        assert_eq!(drag_to(500.0, 5000.0, &ax).1, -12.0);
        let f = drag_to(ax.freq_to_x(1500.0), 100.0, &ax).0;
        assert_eq!(f, f.round());
        assert!((f - 1500.0).abs() <= 1.0);
        assert_eq!(drag_to(-500.0, 100.0, &ax).0, 20.0);
        assert_eq!(drag_to(5000.0, 100.0, &ax).0, 20600.0);
    }

    #[test]
    fn click_without_move_writes_nothing() {
        let mut d = Drag::new(5, 100.0, 100.0);
        d.update(101.0, 101.0);
        assert!(!d.moved);
        d.update(110.0, 100.0);
        assert!(d.moved);
    }

    #[test]
    fn wheel_q_rules() {
        assert_eq!(wheel_q(1.0, -1.0), 1.1);
        assert_eq!(wheel_q(1.1, -1.0), 1.2);
        assert_eq!(wheel_q(1.0, 1.0), 0.9);
        assert_eq!(wheel_q(5.0, -1.0), 5.5);
        assert_eq!(wheel_q(0.4, 1.0), 0.4);
        assert_eq!(wheel_q(19.5, -1.0), 20.0);
    }

    #[test]
    fn arrow_keys() {
        let b = band(1, 1000.0, 1.0);
        assert_eq!(arrow_step(b, "up").gain_db, 1.1);
        assert_eq!(arrow_step(b, "down").gain_db, 0.9);
        assert_eq!(arrow_step(band(1, 1000.0, 12.0), "up").gain_db, 12.0);
        assert_eq!(
            arrow_step(b, "right").freq_hz,
            (1000.0 * 2f64.powf(1.0 / 24.0)).round()
        );
        assert_eq!(
            arrow_step(b, "left").freq_hz,
            (1000.0 / 2f64.powf(1.0 / 24.0)).round()
        );
        assert_eq!(arrow_step(b, "pageup").q, 1.1);
        assert_eq!(arrow_step(b, "pagedown").q, 0.9);
    }

    #[test]
    fn typed_values() {
        assert_eq!(parse_field("gain", "15"), Some(12.0));
        assert_eq!(parse_field("gain", "-99"), Some(-12.0));
        assert_eq!(parse_field("freq", "5"), Some(20.0));
        assert_eq!(parse_field("freq", "99999"), Some(20600.0));
        assert_eq!(parse_field("q", "100"), Some(20.0));
        assert_eq!(parse_field("q", "0.1"), Some(0.4));
        assert_eq!(parse_field("gain", "-4.54"), Some(-4.5));
        assert_eq!(parse_field("freq", "1000.4"), Some(1000.0));
        assert_eq!(parse_field("gain", "abc"), None);
        assert_eq!(parse_field("gain", ""), None);
        assert_eq!(parse_field("band", "0"), Some(1.0));
        assert_eq!(parse_field("band", "40"), Some(31.0));
    }

    #[test]
    fn band_selection_wraps() {
        assert_eq!(next_band(31, 1), 1);
        assert_eq!(next_band(1, -1), 31);
        assert_eq!(next_band(12, 1), 13);
        assert_eq!(next_band(12, -1), 11);
    }

    #[test]
    fn curve_has_one_point_per_frequency_and_stays_in_the_plot() {
        let ax = axis();
        let freqs = log_freqs(10.6, 28500.0, 400);
        let cmds = curve_commands(&[band(1, 1000.0, 12.0)], None, None, &ax, &freqs);
        assert_eq!(
            cmds.matches(" L ").count() + cmds.matches("M ").count(),
            400
        );
        assert!(cmds.starts_with("M "));
    }

    #[test]
    fn curve_leaves_out_points_below_the_plot() {
        let ax = axis();
        let freqs = log_freqs(10.6, 28500.0, 400);
        let hpf = Crossover {
            freq_hz: 3000.0,
            slope_db_oct: 24,
            kind: 2,
        };
        let cmds = curve_commands(&[], Some(hpf), None, &ax, &freqs);
        let n = cmds.matches('M').count() + cmds.matches('L').count();
        assert!(n < 400, "stopband points must be dropped, got {n}");
        assert!(n > 100);
        assert!(cmds.starts_with("M "));
    }
}
