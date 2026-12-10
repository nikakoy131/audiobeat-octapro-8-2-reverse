//! The shared geometry contract (`app/shared/layout.json`), compiled into the binary.

use serde_json::Value;

pub const LAYOUT_JSON: &str = include_str!("../../shared/layout.json");

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Rect {
    pub x: f32,
    pub y: f32,
    pub w: f32,
    pub h: f32,
}

pub struct Layout {
    pub doc: Value,
}

impl Layout {
    pub fn load() -> Self {
        Self {
            doc: serde_json::from_str(LAYOUT_JSON).expect("layout.json is valid"),
        }
    }

    fn rect_of(v: &Value) -> Rect {
        let f = |k: &str| v[k].as_f64().unwrap_or(0.0) as f32;
        Rect {
            x: f("x"),
            y: f("y"),
            w: f("w"),
            h: f("h"),
        }
    }

    pub fn region(&self, name: &str) -> Rect {
        Self::rect_of(&self.doc["regions"][name])
    }

    pub fn field(&self, name: &str) -> Rect {
        Self::rect_of(&self.doc["readout_fields"][name])
    }

    pub fn plot(&self) -> Rect {
        let p = &self.doc["plot"];
        let f = |k: &str| p[k].as_f64().unwrap_or(0.0) as f32;
        Rect {
            x: f("x0"),
            y: f("y0"),
            w: f("w"),
            h: f("h"),
        }
    }

    pub fn channel_button(&self, ch: u32) -> Rect {
        let b = &self.doc["channel_buttons"];
        let f = |k: &str| b[k].as_f64().unwrap_or(0.0) as f32;
        Rect {
            x: f("x0") + (ch - 1) as f32 * (f("w") + f("gap")),
            y: f("y"),
            w: f("w"),
            h: f("h"),
        }
    }

    pub fn channel_count(&self) -> u32 {
        self.doc["channel_buttons"]["count"].as_u64().unwrap_or(10) as u32
    }

    pub fn color(&self, name: &str) -> (u8, u8, u8) {
        let s = self.doc["colors"][name]
            .as_str()
            .unwrap_or("#ffffff")
            .trim_start_matches('#');
        let p = |i: usize| u8::from_str_radix(&s[i..i + 2], 16).unwrap_or(255);
        (p(0), p(2), p(4))
    }

    pub fn f64_at(&self, group: &str, key: &str) -> f64 {
        self.doc[group][key].as_f64().unwrap_or(0.0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn contract_rectangles() {
        let l = Layout::load();
        assert_eq!(
            l.region("badge"),
            Rect {
                x: 224.0,
                y: 27.0,
                w: 135.0,
                h: 28.0
            }
        );
        assert_eq!(
            l.channel_button(1),
            Rect {
                x: 101.0,
                y: 501.0,
                w: 70.0,
                h: 26.0
            }
        );
        assert_eq!(l.channel_button(10).x, 101.0 + 9.0 * 94.0);
        assert_eq!(l.channel_count(), 10);
        assert_eq!(l.color("badge_connected"), (0x2d, 0x92, 0x79));
    }
}
