//! Metrics hooks (research.md C11): with `OCTAPRO_METRICS_FILE` set, append JSON lines for
//! `ready`, per-second `frames` while dragging and `release` (wall-clock ms).

use std::io::Write;
use std::path::PathBuf;
use std::time::Instant;

pub struct Metrics {
    path: Option<PathBuf>,
    ready_sent: bool,
    count: u64,
    window_start: Option<Instant>,
}

impl Metrics {
    pub fn from_env() -> Self {
        Self {
            path: std::env::var_os("OCTAPRO_METRICS_FILE").map(PathBuf::from),
            ready_sent: false,
            count: 0,
            window_start: None,
        }
    }

    fn write(&self, event: &str, extra: serde_json::Value) {
        let Some(path) = &self.path else { return };
        let t_ms = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_millis())
            .unwrap_or(0);
        let mut line = serde_json::json!({"t_ms": t_ms, "event": event});
        if let (Some(o), Some(e)) = (line.as_object_mut(), extra.as_object()) {
            o.extend(e.clone());
        }
        if let Ok(mut f) = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(path)
        {
            let _ = writeln!(f, "{line}");
        }
    }

    pub fn ready(&mut self) {
        if !self.ready_sent {
            self.ready_sent = true;
            self.write("ready", serde_json::json!({}));
        }
    }

    pub fn drag_start(&mut self) {
        self.count = 0;
        self.window_start = Some(Instant::now());
    }

    /// Call once per redraw during a drag; emits a `frames` line each full second.
    pub fn frame(&mut self) {
        let Some(start) = self.window_start else {
            return;
        };
        self.count += 1;
        let ms = start.elapsed().as_millis() as u64;
        if ms >= 1000 {
            self.write(
                "frames",
                serde_json::json!({"count": self.count, "window_ms": ms}),
            );
            self.count = 0;
            self.window_start = Some(Instant::now());
        }
    }

    pub fn drag_end(&mut self) {
        if let Some(start) = self.window_start.take() {
            if self.count > 0 {
                let ms = start.elapsed().as_millis() as u64;
                self.write(
                    "frames",
                    serde_json::json!({"count": self.count, "window_ms": ms}),
                );
            }
        }
        self.count = 0;
    }

    pub fn release(&self) {
        self.write("release", serde_json::json!({}));
    }
}
