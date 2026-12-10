//! Axis mapping against app/shared/layout.json.

use eq_math::Axis;
use serde_json::Value;

fn layout() -> Value {
    let path = concat!(env!("CARGO_MANIFEST_DIR"), "/../../shared/layout.json");
    serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap()
}

#[test]
fn plot_corners_map_to_axis_ends() {
    let l = layout();
    let a = Axis::from_layout(&l).unwrap();
    let p = &l["plot"];
    let (x0, y0) = (p["x0"].as_f64().unwrap(), p["y0"].as_f64().unwrap());
    let (w, h) = (p["w"].as_f64().unwrap(), p["h"].as_f64().unwrap());
    assert!((a.freq_to_x(10.6) - x0).abs() < 1e-9);
    assert!((a.freq_to_x(28500.0) - (x0 + w)).abs() < 1e-9);
    assert!((a.gain_to_y(12.0) - y0).abs() < 1e-9);
    assert!((a.gain_to_y(-12.0) - (y0 + h)).abs() < 1e-9);
    assert!((a.gain_to_y(0.0) - (y0 + h / 2.0)).abs() < 1e-9);
}

#[test]
fn round_trips() {
    let a = Axis::from_layout(&layout()).unwrap();
    for f in [20.0, 100.0, 1000.0, 12345.0, 20600.0] {
        assert!((a.x_to_freq(a.freq_to_x(f)) / f - 1.0).abs() < 1e-9);
    }
    for g in [-12.0, -4.5, 0.0, 7.3, 12.0] {
        assert!((a.y_to_gain(a.gain_to_y(g)) - g).abs() < 1e-9);
    }
}

#[test]
fn parameter_frequency_is_clamped_to_20_20600() {
    let a = Axis::from_layout(&layout()).unwrap();
    assert_eq!(a.clamp_freq(5.0), 20.0);
    assert_eq!(a.clamp_freq(30000.0), 20600.0);
    assert_eq!(a.clamp_freq(440.0), 440.0);
}
