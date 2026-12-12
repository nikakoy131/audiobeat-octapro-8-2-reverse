//! Prototype B: native Slint UI (software renderer) around the same engine client as prototype A.

mod graph;
mod layout;
mod metrics;

use std::cell::RefCell;
use std::rc::Rc;
use std::sync::mpsc::Receiver;
use std::time::Duration;

use engine_client::{default_engine_path, ClientConfig, EngineClient, Event, WriteResult};
use eq_math::{Axis, Crossover};
use serde_json::{json, Value};
use slint::{ComponentHandle, ModelRc, SharedString, VecModel};

use graph::{Drag, EqBand};
use layout::{Layout, Rect};

slint::include_modules!();

fn rc(r: Rect) -> Geo {
    Geo {
        x: r.x,
        y: r.y,
        w: r.w,
        h: r.h,
    }
}

fn color(l: &Layout, name: &str) -> slint::Color {
    let (r, g, b) = l.color(name);
    slint::Color::from_rgb_u8(r, g, b)
}

struct State {
    client: EngineClient,
    layout: Layout,
    axis: Axis,
    freqs: Vec<f64>,
    channel: u8,
    bands: Vec<EqBand>,
    hpf: Option<Crossover>,
    lpf: Option<Crossover>,
    bypass: bool,
    selected: Option<u8>,
    drag: Option<Drag>,
    connected: bool,
    status: String,
    metrics: metrics::Metrics,
}

fn crossover(v: &Value) -> Option<Crossover> {
    let kind = match v["type"].as_str()? {
        "lr" => eq_math::LINKWITZ_RILEY,
        "bessel" => eq_math::BESSEL,
        "butterworth" => eq_math::BUTTERWORTH,
        _ => return None,
    };
    Some(Crossover {
        freq_hz: v["freq_hz"].as_f64()?,
        slope_db_oct: v["slope_db_oct"].as_u64()? as u32,
        kind,
    })
}

impl State {
    fn selected_band(&self) -> Option<EqBand> {
        let n = self.selected?;
        self.bands.iter().copied().find(|b| b.band == n)
    }

    fn set_band(&mut self, next: EqBand) {
        if let Some(b) = self.bands.iter_mut().find(|b| b.band == next.band) {
            *b = next;
        }
    }

    fn load_channel(&mut self, ch: u8) {
        self.channel = ch;
        self.selected = None;
        match self.client.call("channel.read", json!({ "ch": ch })) {
            Ok(v) => {
                self.bands = v["eq"]
                    .as_array()
                    .map(|a| {
                        a.iter()
                            .map(|b| EqBand {
                                band: b["band"].as_u64().unwrap_or(0) as u8,
                                freq_hz: b["freq_hz"].as_f64().unwrap_or(1000.0),
                                gain_db: b["gain_db"].as_f64().unwrap_or(0.0),
                                q: b["q"].as_f64().unwrap_or(1.0),
                            })
                            .collect()
                    })
                    .unwrap_or_default();
                self.hpf = crossover(&v["hpf"]);
                self.lpf = crossover(&v["lpf"]);
                self.bypass = v["eq_bypass"].as_bool().unwrap_or(false);
                self.status = format!("channel {ch} read");
                self.metrics.ready();
            }
            Err(e) => self.status = format!("channel.read failed: {e}"),
        }
    }

    /// Write one band now and adopt the quantised values the engine reports.
    fn write(&mut self, next: EqBand) {
        self.set_band(next);
        let params = json!({"ch": self.channel, "band": next.band, "freq_hz": next.freq_hz,
            "gain_db": next.gain_db, "q": next.q});
        match self.client.call_typed::<WriteResult>("eq.set_band", params) {
            Ok(r) => self.adopt(next.band, &r),
            Err(e) => self.status = format!("write failed: {e}"),
        }
    }

    fn adopt(&mut self, band: u8, r: &WriteResult) {
        let a = &r.applied;
        self.set_band(EqBand {
            band,
            freq_hz: a["freq_hz"].as_f64().unwrap_or(0.0),
            gain_db: a["gain_db"].as_f64().unwrap_or(0.0),
            q: a["q"].as_f64().unwrap_or(1.0),
        });
    }

    fn push(&self, ui: &MainWindow) {
        let l = &self.layout;
        let ax = &self.axis;
        let badge = if self.connected {
            "badge_connected"
        } else {
            "badge_disconnected"
        };
        ui.set_badge_text(
            if self.connected {
                "Connected"
            } else {
                "Disconnect"
            }
            .into(),
        );
        ui.set_badge_color(color(l, badge));
        ui.set_status_text(SharedString::from(self.status.as_str()));
        ui.set_bypass(self.bypass);

        let curve = if self.bands.is_empty() {
            String::new()
        } else {
            graph::curve_commands(&self.bands, self.hpf, self.lpf, ax, &self.freqs)
        };
        ui.set_curve_commands(curve.into());

        let accent = color(l, "point_selected");
        let white = color(l, "point");
        let markers: Vec<Mark> = self
            .bands
            .iter()
            .map(|b| Mark {
                text: b.band.to_string().into(),
                x: ax.freq_to_x(b.freq_hz) as f32,
                y: ax.gain_to_y(b.gain_db) as f32,
                color: if Some(b.band) == self.selected {
                    accent
                } else {
                    white
                },
            })
            .collect();
        ui.set_band_markers(ModelRc::new(VecModel::from(markers)));

        let sel = self.selected_band();
        let (qh, caption, band_t, f_t, g_t, q_t) = match sel {
            Some(b) => (
                graph::q_handle_commands(
                    ax.freq_to_x(b.freq_hz),
                    ax.gain_to_y(b.gain_db),
                    l.f64_at("q_handle", "offset"),
                ),
                format!("F:{}Hz. G:{:.1}dB. Q:{:.1}", b.freq_hz, b.gain_db, b.q),
                b.band.to_string(),
                format!("{}", b.freq_hz),
                format!("{:.1}", b.gain_db),
                format!("{:.1}", b.q),
            ),
            None => (
                String::new(),
                String::new(),
                String::new(),
                String::new(),
                String::new(),
                String::new(),
            ),
        };
        ui.set_qhandle_commands(qh.into());
        ui.set_caption(caption.into());
        ui.set_band_text(band_t.into());
        ui.set_freq_text(f_t.into());
        ui.set_gain_text(g_t.into());
        ui.set_q_text(q_t.into());

        let chans: Vec<Chan> = (1..=l.channel_count())
            .map(|c| Chan {
                text: format!("CH{c}").into(),
                rect: rc(l.channel_button(c)),
                selected: c as u8 == self.channel,
            })
            .collect();
        ui.set_channels(ModelRc::new(VecModel::from(chans)));
    }
}

fn init_static(ui: &MainWindow, l: &Layout, ax: &Axis) {
    ui.set_top_bar(rc(l.region("top_bar")));
    ui.set_badge_rect(rc(l.region("badge")));
    ui.set_graph_rect(rc(l.region("graph")));
    ui.set_plot_rect(rc(l.plot()));
    ui.set_status_rect(rc(l.region("status_line")));
    ui.set_prev_rect(rc(l.field("band_prev")));
    ui.set_band_rect(rc(l.field("band_field")));
    ui.set_next_rect(rc(l.field("band_next")));
    ui.set_freq_rect(rc(l.field("freq_field")));
    ui.set_gain_rect(rc(l.field("gain_field")));
    ui.set_q_rect(rc(l.field("q_field")));
    ui.set_bar_color(color(l, "panel_header"));
    ui.set_panel_color(color(l, "panel"));
    ui.set_data_color(color(l, "data"));
    ui.set_grid_color(color(l, "grid"));
    ui.set_zero_color(color(l, "zero_line"));
    ui.set_curve_color(color(l, "curve"));
    ui.set_label_color(color(l, "label"));
    ui.set_accent_color(color(l, "accent"));
    ui.set_qhandle_color(color(l, "q_handle"));
    let gf: Vec<f64> = l.doc["axis"]["grid_freqs_hz"]
        .as_array()
        .map(|a| a.iter().filter_map(Value::as_f64).collect())
        .unwrap_or_default();
    let (grid, zero) = graph::grid_commands(ax, &gf, l.f64_at("axis", "grid_gain_step_db"));
    ui.set_grid_commands(grid.into());
    ui.set_zero_commands(zero.into());
    let label = color(l, "label");
    let mut marks: Vec<Mark> = Vec::new();
    let names = l.doc["axis"]["grid_labels"]
        .as_array()
        .cloned()
        .unwrap_or_default();
    for (f, n) in gf.iter().zip(names) {
        marks.push(Mark {
            text: n.as_str().unwrap_or("").into(),
            x: ax.freq_to_x(*f) as f32,
            y: (ax.y0 + ax.h + 4.0) as f32,
            color: label,
        });
    }
    let step = l.doc["axis"]["label_gain_step_db"].as_f64().unwrap_or(3.0);
    let mut g = ax.gain_max;
    while g >= ax.gain_min - 1e-9 {
        marks.push(Mark {
            text: format!("{g:.0}dB").into(),
            x: (ax.x0 - 22.0) as f32,
            y: (ax.gain_to_y(g) - 7.0) as f32,
            color: label,
        });
        g -= step;
    }
    ui.set_grid_labels(ModelRc::new(VecModel::from(marks)));
}

fn handle_event(st: &mut State, ev: Event) -> bool {
    match ev {
        Event::Connection(c) => {
            let was = st.connected;
            st.connected = c.state == "connected";
            if st.connected && !was {
                let ch = st.channel;
                st.load_channel(ch); // re-read on reconnect; never replays writes
            } else if !st.connected {
                st.bands.clear();
                st.selected = None;
            }
            true
        }
        Event::EngineExited { restarting } => {
            st.connected = false;
            st.bands.clear();
            st.selected = None;
            st.status = if restarting {
                "engine stopped, restarting"
            } else {
                "engine stopped"
            }
            .into();
            true
        }
        Event::Restarted => {
            st.status = "engine restarted".into();
            true
        }
        Event::Log(l) => {
            st.status = format!("{}: {}", l.level, l.message);
            true
        }
        _ => false,
    }
}

fn run(rx: Receiver<Event>, client: EngineClient) {
    let layout = Layout::load();
    let axis = Axis::from_layout(&layout.doc).expect("axis in layout.json");
    let freqs = graph::log_freqs(
        layout.f64_at("axis", "freq_min_hz"),
        layout.f64_at("axis", "freq_max_hz"),
        layout.doc["curve"]["min_points"].as_u64().unwrap_or(400) as usize,
    );
    let ui = MainWindow::new().expect("window");
    init_static(&ui, &layout, &axis);
    let hello = client.hello();
    let st = Rc::new(RefCell::new(State {
        client: client.clone(),
        layout,
        axis,
        freqs,
        channel: 1,
        bands: Vec::new(),
        hpf: None,
        lpf: None,
        bypass: false,
        selected: None,
        drag: None,
        connected: false,
        status: format!("engine {}, api {}", hello.engine_version, hello.api_version),
        metrics: metrics::Metrics::from_env(),
    }));
    st.borrow().push(&ui);

    let weak = ui.as_weak();
    {
        let (st, weak) = (st.clone(), weak.clone());
        ui.on_channel_clicked(move |ch| {
            let (mut s, Some(u)) = (st.borrow_mut(), weak.upgrade()) else {
                return;
            };
            s.load_channel(ch as u8);
            s.push(&u);
        });
    }
    {
        let (st, weak) = (st.clone(), weak.clone());
        ui.on_plot_pressed(move |x, y| {
            let (mut s, Some(u)) = (st.borrow_mut(), weak.upgrade()) else {
                return;
            };
            if let Some(n) = graph::hit_test(&s.bands, f64::from(x), f64::from(y), &s.axis) {
                s.selected = Some(n);
                s.drag = Some(Drag::new(n, f64::from(x), f64::from(y)));
                s.metrics.drag_start();
                s.push(&u);
            }
        });
    }
    {
        let (st, weak) = (st.clone(), weak.clone());
        ui.on_plot_moved(move |x, y| {
            let (mut s, Some(u)) = (st.borrow_mut(), weak.upgrade()) else {
                return;
            };
            let Some(mut d) = s.drag else { return };
            d.update(f64::from(x), f64::from(y));
            s.drag = Some(d);
            if !d.moved {
                return;
            }
            let Some(cur) = s.bands.iter().copied().find(|b| b.band == d.band) else {
                return;
            };
            let (f, g) = graph::drag_to(f64::from(x), f64::from(y), &s.axis);
            s.set_band(EqBand {
                freq_hz: f,
                gain_db: g,
                ..cur
            });
            s.push(&u);
            s.metrics.frame();
            s.client
                .eq_set_band_coalesced(s.channel, d.band, f, g, cur.q);
        });
    }
    {
        let (st, weak) = (st.clone(), weak.clone());
        ui.on_plot_released(move || {
            let (mut s, Some(u)) = (st.borrow_mut(), weak.upgrade()) else {
                return;
            };
            let Some(d) = s.drag.take() else { return };
            s.metrics.drag_end();
            if !d.moved {
                return; // a click only selects
            }
            s.metrics.release();
            match s.client.eq_flush(s.channel, d.band) {
                Ok(Some(r)) => s.adopt(d.band, &r),
                Ok(None) => {}
                Err(e) => s.status = format!("write failed: {e}"),
            }
            s.push(&u);
        });
    }
    {
        let (st, weak) = (st.clone(), weak.clone());
        // winit on X11 reports one wheel notch as two events (legacy button + XInput2 scroll);
        // a notch is therefore only counted when 40 ms have passed since the previous one.
        let last = std::cell::Cell::new(None::<std::time::Instant>);
        ui.on_plot_wheel(move |dir| {
            let now = std::time::Instant::now();
            if last
                .replace(Some(now))
                .is_some_and(|t| now.duration_since(t) < Duration::from_millis(40))
            {
                return;
            }
            let (mut s, Some(u)) = (st.borrow_mut(), weak.upgrade()) else {
                return;
            };
            if let Some(b) = s.selected_band() {
                let q = graph::wheel_q(b.q, f64::from(dir));
                s.write(EqBand { q, ..b });
                s.push(&u);
            }
        });
    }
    {
        let (st, weak) = (st.clone(), weak.clone());
        ui.on_key_step(move |key| {
            let (mut s, Some(u)) = (st.borrow_mut(), weak.upgrade()) else {
                return;
            };
            if let Some(b) = s.selected_band() {
                s.write(graph::arrow_step(b, key.as_str()));
                s.push(&u);
            }
        });
    }
    {
        let (st, weak) = (st.clone(), weak.clone());
        ui.on_band_step(move |dir| {
            let (mut s, Some(u)) = (st.borrow_mut(), weak.upgrade()) else {
                return;
            };
            let from = s.selected.unwrap_or(if dir > 0 { 31 } else { 1 });
            s.selected = Some(graph::next_band(from, dir as i8));
            s.push(&u);
        });
    }
    {
        let (st, weak) = (st.clone(), weak.clone());
        ui.on_field_accepted(move |kind, text| {
            let (mut s, Some(u)) = (st.borrow_mut(), weak.upgrade()) else {
                return;
            };
            match graph::parse_field(kind.as_str(), text.as_str()) {
                None => {}
                Some(v) if kind == "band" => s.selected = Some(v as u8),
                Some(v) => {
                    if let Some(b) = s.selected_band() {
                        let next = match kind.as_str() {
                            "freq" => EqBand { freq_hz: v, ..b },
                            "gain" => EqBand { gain_db: v, ..b },
                            _ => EqBand { q: v, ..b },
                        };
                        s.write(next);
                    }
                }
            }
            s.push(&u);
        });
    }

    // Engine events arrive on a channel; a timer on the UI thread applies them.
    let timer = slint::Timer::default();
    {
        let (st, weak) = (st.clone(), weak.clone());
        timer.start(
            slint::TimerMode::Repeated,
            Duration::from_millis(30),
            move || {
                let (mut s, Some(u)) = (st.borrow_mut(), weak.upgrade()) else {
                    return;
                };
                let mut dirty = false;
                while let Ok(ev) = rx.try_recv() {
                    dirty |= handle_event(&mut s, ev);
                }
                if dirty {
                    s.push(&u);
                }
            },
        );
    }
    let _ = ui.run();
    drop(timer);
    client.shutdown();
}

fn main() {
    if std::env::var_os("SLINT_BACKEND").is_none() {
        std::env::set_var("SLINT_BACKEND", "winit-software");
    }
    let transport = std::env::var("OCTAPRO_TRANSPORT").unwrap_or_else(|_| "usb".into());
    let (client, rx) = match EngineClient::spawn(ClientConfig::new(default_engine_path())) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("cannot start the engine: {e}");
            std::process::exit(2);
        }
    };
    client.supervise(&transport);
    run(rx, client);
}
