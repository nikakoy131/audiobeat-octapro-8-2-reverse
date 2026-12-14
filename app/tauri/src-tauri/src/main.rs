// GUI subsystem in release builds: no console window next to the app on Windows.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

//! Desktop shell: owns the engine process (via `engine-client`), forwards engine events to the
//! web UI and exposes a few commands. Everything device-related stays in the engine; the web UI
//! decides when to connect (auto-connect, retry, user disconnect).

use std::sync::{Arc, Mutex};
use std::thread;

use engine_client::unpack::cleanup_siblings;
use engine_client::{ClientConfig, EngineClient, Error, Event};
use serde_json::{json, Value};
use tauri::{Emitter, Manager, RunEvent};

mod engine_path;
mod selftest;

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

/// Rate-limited keyed write (`eq:<ch>:<band>`, `gain:<ch>`, `master`, `delay:<ch>`, `hpf:<ch>`,
/// `lpf:<ch>`): latest value wins, at most one send per 33 ms per key.
#[tauri::command]
fn write_coalesced(
    state: tauri::State<'_, Shell>,
    method: String,
    key: String,
    params: Value,
) -> Result<(), String> {
    client(&state)?.write_coalesced(&method, &key, params);
    Ok(())
}

/// Send the held final value of `key` now (pointer-up, Enter, focus-out) and return the reply.
#[tauri::command]
fn write_flush(state: tauri::State<'_, Shell>, key: String) -> Result<Option<Value>, String> {
    client(&state)?.flush(&key).map_err(|e| err_json(&e))
}

/// Forget every held write (device lost).
#[tauri::command]
fn write_drop(state: tauri::State<'_, Shell>) -> Result<(), String> {
    client(&state)?.drop_pending();
    Ok(())
}

/// Start-up settings from the environment (`OCTAPRO_TRANSPORT`, default usb).
#[tauri::command]
fn app_config() -> Value {
    json!({"transport": std::env::var("OCTAPRO_TRANSPORT").unwrap_or_else(|_| "usb".into()),
           "version": env!("CARGO_PKG_VERSION")})
}

/// Write the layout dump (window-relative element rectangles and displayed values) to the file
/// named by `OCTAPRO_LAYOUT_DUMP`; a no-op when the variable is not set.
#[tauri::command]
fn layout_dump(dump: Value) {
    let Some(path) = std::env::var_os("OCTAPRO_LAYOUT_DUMP") else {
        return;
    };
    let _ = std::fs::write(path, dump.to_string());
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

fn start_engine(app: tauri::AppHandle) {
    let (program, unpacked) = match engine_path::resolve_for_app(app.path().resource_dir().ok()) {
        Ok((program, _source, unpacked)) => (program, unpacked),
        Err(message) => {
            let _ = app.emit("engine-event", json!({"kind": "fatal", "message": message}));
            return;
        }
    };
    let (client, rx) = match EngineClient::spawn(ClientConfig::new(program)) {
        Ok(v) => v,
        Err(e) => {
            let _ = app.emit(
                "engine-event",
                json!({"kind": "fatal", "message": e.to_string()}),
            );
            return;
        }
    };
    // Embedded builds: drop caches of older versions once this one runs.
    if let Some(u) = &unpacked {
        if let (Some(root), Some(key)) = (u.dir.parent(), u.dir.file_name()) {
            cleanup_siblings(root, &key.to_string_lossy());
        }
    }
    *app.state::<Shell>().client.lock().unwrap() = Some(client.clone());
    let hello = client.hello();
    let _ = app.emit("engine-event", json!({"kind": "hello", "hello": hello}));

    // Event forwarder; held writes are dropped when the device goes away (never replayed).
    let a = app.clone();
    thread::spawn(move || {
        for ev in rx {
            let lost = match &ev {
                Event::Connection(c) => c.state == "disconnected",
                Event::EngineExited { .. } => true,
                _ => false,
            };
            if lost {
                client.drop_pending();
            }
            let _ = a.emit("engine-event", event_json(&ev));
        }
    });
}

fn main() {
    if std::env::args().any(|a| a == "--engine-selftest") {
        std::process::exit(selftest::run());
    }
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(Shell::default())
        .invoke_handler(tauri::generate_handler![
            engine_call,
            write_coalesced,
            write_flush,
            write_drop,
            app_config,
            layout_dump,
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
