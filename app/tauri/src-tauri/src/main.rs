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
        Event::Link(l) => json!({"kind": "link", "link": l}),
        Event::WriteState {
            key,
            state,
            pending_count,
            error,
        } => json!({"kind": "write_state", "key": key, "state": state,
            "pending_count": pending_count, "error": error}),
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

/// Run a blocking client call on the blocking pool so the main thread (and the window) never
/// waits for the amp (FR-016).
async fn blocking<T, F>(f: F) -> Result<T, String>
where
    T: Send + 'static,
    F: FnOnce() -> Result<T, Error> + Send + 'static,
{
    tauri::async_runtime::spawn_blocking(f)
        .await
        .map_err(|e| json!({"code": -1, "message": e.to_string()}).to_string())?
        .map_err(|e| err_json(&e))
}

/// `tag` lets the UI cancel the request while it is queued (`engine_cancel`).
#[tauri::command]
async fn engine_call(
    state: tauri::State<'_, Shell>,
    method: String,
    params: Value,
    tag: Option<String>,
) -> Result<Value, String> {
    let c = client(&state)?;
    blocking(move || match tag {
        Some(t) => c.call_tagged(&t, &method, params),
        None => c.call(&method, params),
    })
    .await
}

/// Cancel queued requests registered under `tags`; returns the cancelled engine ids.
#[tauri::command]
async fn engine_cancel(
    state: tauri::State<'_, Shell>,
    tags: Vec<String>,
) -> Result<Vec<u64>, String> {
    let c = client(&state)?;
    blocking(move || c.cancel_tags(&tags)).await
}

/// Reply-driven keyed write (`eq:<ch>:<band>`, `gain:<ch>`, `master`, `mute:<ch>`, ...): one in
/// flight per key, the newest value is held and sent on the reply; progress arrives as
/// `write_state` events.
#[tauri::command]
async fn write_coalesced(
    state: tauri::State<'_, Shell>,
    method: String,
    key: String,
    params: Value,
) -> Result<(), String> {
    let c = client(&state)?;
    blocking(move || {
        c.write_coalesced(&method, &key, params);
        Ok(())
    })
    .await
}

/// Send the held final value of `key` now (pointer-up, Enter, focus-out); does not wait.
#[tauri::command]
async fn write_flush(state: tauri::State<'_, Shell>, key: String) -> Result<Option<Value>, String> {
    let c = client(&state)?;
    blocking(move || c.flush(&key)).await
}

/// After a reconnect and its reads: send each waiting write once.
#[tauri::command]
async fn write_resume(state: tauri::State<'_, Shell>) -> Result<(), String> {
    let c = client(&state)?;
    blocking(move || {
        c.write_resume();
        Ok(())
    })
    .await
}

/// Forget every pending and waiting write (user disconnect only).
#[tauri::command]
async fn write_drop_user(state: tauri::State<'_, Shell>) -> Result<(), String> {
    let c = client(&state)?;
    blocking(move || {
        c.write_drop();
        Ok(())
    })
    .await
}

/// Start-up settings: `settings.get` of the engine (per-user config), `OCTAPRO_TRANSPORT`
/// overrides the transport. Falls back to the environment while the engine is not up yet.
#[tauri::command]
async fn app_config(state: tauri::State<'_, Shell>) -> Result<Value, String> {
    let client = state.client.lock().unwrap().clone();
    let settings = match client {
        Some(c) => blocking(move || c.call("settings.get", json!({})))
            .await
            .unwrap_or(Value::Null),
        None => Value::Null,
    };
    Ok(config_json(
        &settings,
        std::env::var("OCTAPRO_TRANSPORT").ok().as_deref(),
        std::env::var("OCTAPRO_BLE_KIND").ok().as_deref(),
    ))
}

/// `transport_source` tells the app whether the transport came from the environment (developer
/// and VM use: unbounded retries), the saved settings, or the built-in default; `ble_kind` is
/// the transport kind to use for Bluetooth (`ble-sim` lets the VM scan the simulator).
fn config_json(settings: &Value, env_transport: Option<&str>, env_ble_kind: Option<&str>) -> Value {
    let saved = settings["transport"].as_str();
    let (transport, source) = match (env_transport, saved) {
        (Some(t), _) => (t.to_string(), "env"),
        (None, Some(t)) => (t.to_string(), "settings"),
        (None, None) => ("usb".to_string(), "default"),
    };
    let ble_kind = match env_ble_kind {
        Some(k @ ("ble" | "ble-sim")) => k,
        _ if transport == "ble-sim" => "ble-sim",
        _ => "ble",
    };
    json!({"transport": transport, "transport_source": source, "ble_kind": ble_kind,
           "version": env!("CARGO_PKG_VERSION"),
           "ble": settings.get("ble").cloned().unwrap_or(Value::Null)})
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

    // Event forwarder. Held writes are kept on loss (the client turns them into `waiting` and
    // the UI resumes them after the reconnect reads); only a user disconnect drops them.
    let a = app.clone();
    thread::spawn(move || {
        for ev in rx {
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
            engine_cancel,
            write_coalesced,
            write_flush,
            write_resume,
            write_drop_user,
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn config_env_overrides_the_saved_transport() {
        let saved = json!({"transport": "ble", "ble": {"address": null, "name": "AB OctaPro BLE"}});
        assert_eq!(config_json(&saved, None, None)["transport"], "ble");
        assert_eq!(config_json(&saved, Some("hid"), None)["transport"], "hid");
        assert_eq!(config_json(&Value::Null, None, None)["transport"], "usb");
        assert_eq!(
            config_json(&saved, None, None)["ble"]["name"],
            "AB OctaPro BLE"
        );
    }

    #[test]
    fn config_reports_where_the_transport_came_from() {
        let saved = json!({"transport": "ble"});
        assert_eq!(
            config_json(&saved, Some("hid"), None)["transport_source"],
            "env"
        );
        assert_eq!(
            config_json(&saved, None, None)["transport_source"],
            "settings"
        );
        let none = config_json(&Value::Null, None, None);
        assert_eq!(none["transport_source"], "default");
        assert_eq!(none["transport"], "usb");
    }

    #[test]
    fn config_ble_kind_comes_from_env_or_the_transport() {
        let none = Value::Null;
        assert_eq!(config_json(&none, None, None)["ble_kind"], "ble");
        assert_eq!(
            config_json(&none, None, Some("ble-sim"))["ble_kind"],
            "ble-sim"
        );
        assert_eq!(
            config_json(&none, Some("ble-sim"), None)["ble_kind"],
            "ble-sim"
        );
        assert_eq!(
            config_json(&none, Some("hid"), Some("ble"))["ble_kind"],
            "ble"
        );
        assert_eq!(config_json(&none, None, Some("bogus"))["ble_kind"], "ble");
    }

    #[test]
    fn link_and_write_state_events_are_forwarded() {
        let e = Event::WriteState {
            key: "gain:2".into(),
            state: "pending".into(),
            pending_count: 3,
            error: None,
        };
        let v = event_json(&e);
        assert_eq!(v["kind"], "write_state");
        assert_eq!(v["pending_count"], 3);
    }
}
