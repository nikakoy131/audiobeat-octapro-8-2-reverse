//! The Rust curve maths against the golden file written by scripts/gen_eq_golden.py.

use eq_math::{channel_response_db, Band, Crossover};
use serde_json::Value;

fn xo(v: &Value) -> Option<Crossover> {
    let a = v.as_array()?;
    Some(Crossover {
        freq_hz: a[0].as_f64()?,
        slope_db_oct: a[1].as_u64()? as u32,
        kind: a[2].as_u64()? as u8,
    })
}

#[test]
fn matches_the_python_reference_within_0_01_db() {
    let path = concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/../../shared/golden/eq_curve.json"
    );
    let doc: Value = serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    let fs = doc["fs"].as_f64().unwrap();
    let freqs: Vec<f64> = doc["freqs"]
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_f64().unwrap())
        .collect();
    let cases = doc["cases"].as_array().unwrap();
    assert!(cases.len() >= 6);
    for case in cases {
        let bands: Vec<Band> = case["bands"]
            .as_array()
            .unwrap()
            .iter()
            .map(|b| Band {
                freq_hz: b[0].as_f64().unwrap(),
                gain_db: b[1].as_f64().unwrap(),
                q: b[2].as_f64().unwrap(),
            })
            .collect();
        let got = channel_response_db(&bands, xo(&case["hpf"]), xo(&case["lpf"]), &freqs, fs);
        let want = case["response_db"].as_array().unwrap();
        assert_eq!(got.len(), want.len());
        for (i, (g, w)) in got.iter().zip(want).enumerate() {
            let w = w.as_f64().unwrap();
            assert!(
                (g - w).abs() <= 0.01,
                "{} @ {} Hz: got {g}, want {w}",
                case["name"],
                freqs[i]
            );
        }
    }
}
