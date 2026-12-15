//! Scripted stand-in for the octapro engine, used only by this crate's integration tests.
//!
//! Speaks the line protocol of contracts/engine-api.md. Env knobs:
//! `FAKE_API` (api_version in hello, default 2), `FAKE_IGNORE_SHUTDOWN=1` (keeps running after
//! `engine.shutdown`). Options: `--latency-ms N` (device methods are answered after N ms, in
//! order, like the amp), `--drop-every N` (every Nth `*.set_*` write is answered with TIMEOUT),
//! `--chatty-ms N` (emits `event.link` every N ms). Test methods: `test.echo` (returns params),
//! `test.silent` (no reply), `test.events` (emits two events before replying), `test.noise`
//! (writes a non-JSON line first), `test.exit` (exits at once), `test.stats` (per key: received
//! count, last params, max requests outstanding at once).

use std::collections::HashMap;
use std::io::{BufRead, Write};
use std::sync::mpsc::channel;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use serde_json::{json, Value};

fn out(line: &str) {
    let stdout = std::io::stdout();
    let mut h = stdout.lock();
    let _ = writeln!(h, "{line}");
    let _ = h.flush();
}

fn opt_u64(name: &str) -> u64 {
    let args: Vec<String> = std::env::args().collect();
    args.iter()
        .position(|a| a == name)
        .and_then(|i| args.get(i + 1))
        .and_then(|v| v.parse().ok())
        .unwrap_or(0)
}

#[derive(Default)]
struct Stats {
    outstanding: HashMap<String, u64>,
    max_outstanding: HashMap<String, u64>,
    received: HashMap<String, u64>,
    last: HashMap<String, Value>,
    writes: u64,
}

fn is_device_method(m: &str) -> bool {
    ["channel.", "eq.", "master.", "xover.", "device.connect"]
        .iter()
        .any(|p| m.starts_with(p))
}

fn key_of(method: &str, params: &Value) -> String {
    match params.get("ch") {
        Some(ch) => format!("{method}:{ch}"),
        None => method.to_string(),
    }
}

fn main() {
    let api: u64 = std::env::var("FAKE_API")
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(2);
    let ignore_shutdown = std::env::var("FAKE_IGNORE_SHUTDOWN").is_ok();
    let latency = Duration::from_millis(opt_u64("--latency-ms"));
    let drop_every = opt_u64("--drop-every");
    let chatty = opt_u64("--chatty-ms");
    let stats = Arc::new(Mutex::new(Stats::default()));

    if chatty > 0 {
        std::thread::spawn(move || loop {
            std::thread::sleep(Duration::from_millis(chatty));
            out(
                r#"{"jsonrpc":"2.0","method":"event.link","params":{"transport":"ble-sim","level":"slow","rtt_ms":2300}}"#,
            );
        });
    }

    // worker: answers device methods in order after the latency, like one amp
    let (tx, rx) = channel::<(Value, String, Value, String)>();
    let wstats = Arc::clone(&stats);
    std::thread::spawn(move || {
        for (id, method, params, key) in rx {
            std::thread::sleep(latency);
            let is_write = method.contains(".set_");
            let drop_it = {
                let mut s = wstats.lock().unwrap();
                if let Some(n) = s.outstanding.get_mut(&key) {
                    *n = n.saturating_sub(1);
                }
                if is_write {
                    s.writes += 1;
                }
                drop_every > 0 && is_write && s.writes % drop_every == 0
            };
            if drop_it {
                out(&json!({"jsonrpc":"2.0","id":id,"error":{
                    "code":-32003,"message":"TIMEOUT"}})
                .to_string());
                continue;
            }
            let result = if is_write || method == "eq.set_band" {
                json!({"sent": true, "applied": params, "packet_hex": "00"})
            } else if method == "device.connect" {
                json!({"state": "connected", "transport": "fake"})
            } else {
                json!({"ch": params.get("ch").cloned().unwrap_or(Value::Null)})
            };
            out(&json!({"jsonrpc":"2.0","id":id,"result":result}).to_string());
        }
    });

    let stdin = std::io::stdin();
    for line in stdin.lock().lines() {
        let Ok(line) = line else { break };
        let Ok(req) = serde_json::from_str::<Value>(&line) else {
            continue;
        };
        let id = req["id"].clone();
        let method = req["method"].as_str().unwrap_or("").to_string();
        let params = req["params"].clone();
        let reply = |result: Value| {
            out(&json!({"jsonrpc":"2.0","id":id,"result":result}).to_string());
        };
        if is_device_method(&method) {
            let key = key_of(&method, &params);
            {
                let mut s = stats.lock().unwrap();
                *s.received.entry(key.clone()).or_default() += 1;
                s.last.insert(key.clone(), params.clone());
                let n = {
                    let o = s.outstanding.entry(key.clone()).or_default();
                    *o += 1;
                    *o
                };
                let m = s.max_outstanding.entry(key.clone()).or_default();
                *m = (*m).max(n);
            }
            let _ = tx.send((id, method, params, key));
            continue;
        }
        match method.as_str() {
            "engine.hello" => reply(json!({
                "api_version": api, "engine_version": "fake", "methods": [],
                "transports": ["fake"], "platform": "linux"})),
            "engine.shutdown" => {
                reply(json!({}));
                if !ignore_shutdown {
                    break;
                }
            }
            "test.echo" => reply(params),
            "test.silent" => {}
            "test.events" => {
                out(
                    r#"{"jsonrpc":"2.0","method":"event.connection","params":{"state":"connecting","transport":"fake"}}"#,
                );
                out(
                    r#"{"jsonrpc":"2.0","method":"event.knob","params":{"volume_db":-10.0,"knob_step":18,"knob_exact":true,"source":3,"source_name":"usb_audio"}}"#,
                );
                reply(json!({"ok": true}));
            }
            "test.link" => {
                out(
                    r#"{"jsonrpc":"2.0","method":"event.link","params":{"transport":"ble-sim","level":"very_slow","level_class":"op","rtt_ms":3000,"queue_depth":2,"mtu":23,"mtu_low":true,"simulated":true,"op":{"last_ms":3000,"ewma_ms":3000,"p95_ms":3100,"max_ms":3100,"samples":4},"block":{}}}"#,
                );
                reply(json!({"ok": true}));
            }
            "test.disconnect" => {
                out(
                    r#"{"jsonrpc":"2.0","method":"event.connection","params":{"state":"disconnected","transport":"fake","reason":"lost"}}"#,
                );
                reply(json!({"ok": true}));
            }
            "test.stats" => {
                let s = stats.lock().unwrap();
                reply(json!({
                    "received": s.received,
                    "last": s.last,
                    "max_outstanding": s.max_outstanding,
                }));
            }
            "link.stats" => reply(json!({"transport": "fake", "level": "good", "rtt_ms": 7})),
            "link.log" => reply(json!({"lines": ["a", "b"]})),
            "requests.cancel" => reply(json!({"cancelled": params["ids"]})),
            "test.noise" => {
                out("this is not json");
                reply(json!({"ok": true}));
            }
            "test.exit" => std::process::exit(3),
            _ => out(&json!({"jsonrpc":"2.0","id":id,"error":{
                "code":-32601,"message":"METHOD_NOT_FOUND"}})
            .to_string()),
        }
    }
    if ignore_shutdown {
        // a stuck engine: ignores shutdown and EOF until killed
        loop {
            std::thread::sleep(Duration::from_secs(60));
        }
    }
}
