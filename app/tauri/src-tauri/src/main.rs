//! Prototype A shell: owns the engine process (via `engine-client`), forwards engine events to
//! the web UI and exposes three commands. Everything device-related stays in the engine.

use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Duration;

use engine_client::{default_engine_path, ClientConfig, EngineClient, Error, Event};
use serde_json::{json, Value};
use tauri::{Emitter, Manager, RunEvent};

#[derive(Default)]
struct Shell {
    client: Mutex<Option<EngineClient>>,
}

fn event_json(e: &Event) -> Value {
    match e {
        Event::Connection(c) => json!({"kind": "connection", "state": c.state,
            "transport": c.transport, "reason": c.reason}),
        Event::Knob(k) => json!({"kind": "knob", "knob": k}),
        Event::Log(l) => json!({"kind": "log", "level": l.level, "message": l.message}),
        Event::Other { method, params } => json!({"kind": "other", "method": method,
            "params": params}),
        Event::Diag(line) => json!({"kind": "diag", "line": line}),
        Event::EngineExited { restarting } => json!({"kind": "engine_exited",
            "restarting": restarting}),
        Event::Restarted => json!({"kind": "restarted"}),
    }
}

fn err_json(e: &Error) -> String {
    match e {
        Error::Rpc {
            code,
            message,
            data,
        } => json!({"code": code, "message": message, "data": data}).to_string(),
        other => json!({"code": -1, "message": other.to_string()}).to_string(),
    }
}

fn client(state: &tauri::State<'_, Shell>) -> Result<EngineClient, String> {
    state
        .client
        .lock()
        .unwrap()
        .clone()
        .ok_or_else(|| json!({"code": -1, "message": "engine not started"}).to_string())
}

#[tauri::command]
fn engine_call(
    state: tauri::State<'_, Shell>,
    method: String,
    params: Value,
) -> Result<Value, String> {
    let c = client(&state)?;
    c.call(&method, params).map_err(|e| err_json(&e))
}

#[tauri::command]
fn eq_set_band_coalesced(
    state: tauri::State<'_, Shell>,
    ch: u8,
    band: u8,
    freq_hz: f64,
    gain_db: f64,
    q: f64,
) -> Result<(), String> {
    client(&state)?.eq_set_band_coalesced(ch, band, freq_hz, gain_db, q);
    Ok(())
}

#[tauri::command]
fn eq_flush(state: tauri::State<'_, Shell>, ch: u8, band: u8) -> Result<Option<Value>, String> {
    let r = client(&state)?
        .eq_flush(ch, band)
        .map_err(|e| err_json(&e))?;
    Ok(r.map(|w| serde_json::to_value(w).unwrap_or(Value::Null)))
}

/// Append one metrics line (`{"t_ms":<epoch ms>,"event":...}`) when `OCTAPRO_METRICS_FILE` is set.
#[tauri::command]
fn metrics_line(event: String, extra: Value) {
    let Some(path) = std::env::var_os("OCTAPRO_METRICS_FILE") else {
        return;
    };
    let t_ms = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_millis())
        .unwrap_or(0);
    let mut line = json!({"t_ms": t_ms, "event": event});
    if let (Some(obj), Some(more)) = (line.as_object_mut(), extra.as_object()) {
        obj.extend(more.clone());
    }
    if let Ok(mut f) = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(path)
    {
        use std::io::Write;
        let _ = writeln!(f, "{line}");
    }
}

fn engine_program(app: &tauri::AppHandle) -> PathBuf {
    if std::env::var_os(engine_client::process::ENGINE_ENV).is_some() {
        return default_engine_path();
    }
    let name = if cfg!(windows) {
        "octapro-engine.exe"
    } else {
        "octapro-engine"
    };
    if let Ok(res) = app.path().resource_dir() {
        let p = res.join("engine").join(name);
        if p.exists() {
            return p;
        }
    }
    default_engine_path()
}

/// Connect the device and subscribe; used at start, after an engine restart and by the
/// reconnect loop.
fn connect_and_subscribe(c: &EngineClient, transport: &str) -> Result<(), Error> {
    c.connect(transport)?;
    c.subscribe(&["knob", "connection"])?;
    Ok(())
}

fn start_engine(app: tauri::AppHandle) {
    let transport = std::env::var("OCTAPRO_TRANSPORT").unwrap_or_else(|_| "usb".into());
    let (client, rx) = match EngineClient::spawn(ClientConfig::new(engine_program(&app))) {
        Ok(v) => v,
        Err(e) => {
            let _ = app.emit(
                "engine-event",
                json!({"kind": "fatal", "message": e.to_string()}),
            );
            return;
        }
    };
    *app.state::<Shell>().client.lock().unwrap() = Some(client.clone());
    let hello = client.hello();
    let _ = app.emit("engine-event", json!({"kind": "hello", "hello": hello}));

    // Event forwarder (also reconnects after an engine restart).
    let (a, c, t) = (app.clone(), client.clone(), transport.clone());
    thread::spawn(move || {
        for ev in rx {
            let _ = a.emit("engine-event", event_json(&ev));
            if matches!(ev, Event::Restarted) {
                let _ = connect_and_subscribe(&c, &t);
            }
        }
    });

    // Reconnect loop: whenever the engine reports disconnected, try again once a second.
    let (a, c, t) = (app, client, transport);
    thread::spawn(move || loop {
        let state = c
            .call("device.status", json!({}))
            .ok()
            .and_then(|v| v["state"].as_str().map(str::to_owned));
        if state.as_deref() == Some("disconnected") {
            let _ = connect_and_subscribe(&c, &t);
        }
        if a.get_webview_window("main").is_none() {
            return;
        }
        thread::sleep(Duration::from_millis(1000));
    });
}

fn main() {
    let app = tauri::Builder::default()
        .manage(Shell::default())
        .invoke_handler(tauri::generate_handler![
            engine_call,
            eq_set_band_coalesced,
            eq_flush,
            metrics_line
        ])
        .setup(|app| {
            let handle = app.handle().clone();
            thread::spawn(move || start_engine(handle));
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building the application");
    let done = Arc::new(Mutex::new(false));
    app.run(move |handle, event| {
        if let RunEvent::Exit = event {
            let mut d = done.lock().unwrap();
            if !*d {
                *d = true;
                if let Some(c) = handle.state::<Shell>().client.lock().unwrap().take() {
                    c.shutdown();
                }
            }
        }
    });
}
