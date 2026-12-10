//! Scripted stand-in for the octapro engine, used only by this crate's integration tests.
//!
//! Speaks the line protocol of contracts/engine-api.md. Env knobs:
//! `FAKE_API` (api_version in hello, default 1), `FAKE_IGNORE_SHUTDOWN=1` (keeps running after
//! `engine.shutdown`). Test methods: `test.echo` (returns params), `test.silent` (no reply),
//! `test.events` (emits two events before replying), `test.noise` (writes a non-JSON line
//! first), `test.exit` (exits at once), `test.log_set_band` (records `eq.set_band` calls).

use std::io::{BufRead, Write};

fn out(line: &str) {
    let stdout = std::io::stdout();
    let mut h = stdout.lock();
    let _ = writeln!(h, "{line}");
    let _ = h.flush();
}

fn main() {
    let api: u64 = std::env::var("FAKE_API")
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(1);
    let ignore_shutdown = std::env::var("FAKE_IGNORE_SHUTDOWN").is_ok();
    let stdin = std::io::stdin();
    for line in stdin.lock().lines() {
        let Ok(line) = line else { break };
        let Ok(req) = serde_json::from_str::<serde_json::Value>(&line) else {
            continue;
        };
        let id = req["id"].clone();
        let method = req["method"].as_str().unwrap_or("");
        let params = req["params"].clone();
        let reply = |result: serde_json::Value| {
            out(&serde_json::json!({"jsonrpc":"2.0","id":id,"result":result}).to_string());
        };
        match method {
            "engine.hello" => reply(serde_json::json!({
                "api_version": api, "engine_version": "fake", "methods": [],
                "transports": ["fake"], "platform": "linux"})),
            "engine.shutdown" => {
                reply(serde_json::json!({}));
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
                reply(serde_json::json!({"ok": true}));
            }
            "test.noise" => {
                out("this is not json");
                reply(serde_json::json!({"ok": true}));
            }
            "test.exit" => std::process::exit(3),
            "eq.set_band" => reply(serde_json::json!({
                "sent": true, "applied": params, "packet_hex": "00"})),
            _ => out(&serde_json::json!({"jsonrpc":"2.0","id":id,"error":{
                "code":-32601,"message":"METHOD_NOT_FOUND"}})
            .to_string()),
        }
    }
    if ignore_shutdown {
        // a stuck engine: ignores shutdown and EOF until killed
        loop {
            std::thread::sleep(std::time::Duration::from_secs(60));
        }
    }
}
