//! `--engine-selftest`: start the engine, say hello, connect the fake transport, shut down.
//! Runs before the Tauri builder (no window, no WebView). Exit 0 on success, 1 otherwise; the
//! JSON report goes to stderr and to the file named by `OCTAPRO_SELFTEST_REPORT`.

use std::time::{Duration, Instant};

use engine_client::{BleInfo, ClientConfig, EngineClient, API_VERSION};
use serde_json::{json, Value};

use crate::engine_path::resolve_for_app;

pub const REPORT_ENV: &str = "OCTAPRO_SELFTEST_REPORT";
const RPC_TIMEOUT: Duration = Duration::from_secs(30);

#[derive(Debug, Default, Clone)]
pub struct Report {
    pub ok: bool,
    pub error: Option<String>,
    pub engine_source: Option<String>,
    pub engine_path: Option<String>,
    pub extracted: Option<bool>,
    pub extract_ms: Option<u128>,
    pub hello_ms: Option<u128>,
    pub api_version: Option<u64>,
    pub engine_version: Option<String>,
    pub ble_available: Option<bool>,
    pub ble_backend: Option<String>,
}

/// Dev engines without the `ble` extra can set this to skip the Bluetooth requirement.
pub const ALLOW_NO_BLE_ENV: &str = "OCTAPRO_SELFTEST_ALLOW_NO_BLE";

/// The hello checks of the self-test: api version, engine version, Bluetooth backend importable.
pub fn check_hello(
    api_version: u64,
    engine_version: &str,
    ble: Option<&BleInfo>,
    allow_no_ble: bool,
) -> Result<(), String> {
    if api_version != API_VERSION {
        return Err(format!("api_version {api_version} != {API_VERSION}"));
    }
    if engine_version.trim().is_empty() {
        return Err("empty engine_version".to_string());
    }
    if !allow_no_ble && !ble.is_some_and(|b| b.available) {
        let why = ble
            .and_then(|b| b.error.clone())
            .unwrap_or_else(|| "hello.ble missing".into());
        return Err(format!("Bluetooth backend not available: {why}"));
    }
    Ok(())
}

pub fn report_json(r: &Report) -> Value {
    json!({
        "ok": r.ok,
        "error": r.error,
        "engine_source": r.engine_source,
        "engine_path": r.engine_path,
        "extracted": r.extracted,
        "extract_ms": r.extract_ms,
        "hello_ms": r.hello_ms,
        "api_version": r.api_version,
        "engine_version": r.engine_version,
        "ble_available": r.ble_available,
        "ble_backend": r.ble_backend,
    })
}

fn exec(r: &mut Report) -> Result<(), String> {
    let (program, source, unpacked) = resolve_for_app(None)?;
    r.engine_source = Some(source.as_str().to_string());
    r.engine_path = Some(program.display().to_string());
    if let Some(u) = &unpacked {
        r.extracted = Some(u.extracted);
        r.extract_ms = Some(u.millis);
    }
    let mut cfg = ClientConfig::new(program).env("OCTAPRO_TRANSPORT", "fake");
    cfg.request_timeout = RPC_TIMEOUT;
    cfg.restart_once = false;
    let t0 = Instant::now();
    let (client, _events) = EngineClient::spawn(cfg).map_err(|e| format!("engine start: {e}"))?;
    r.hello_ms = Some(t0.elapsed().as_millis());
    let hello = client.hello();
    r.api_version = Some(hello.api_version);
    r.engine_version = Some(hello.engine_version.clone());
    r.ble_available = hello.ble.as_ref().map(|b| b.available);
    r.ble_backend = hello.ble.as_ref().and_then(|b| b.backend.clone());
    let allow_no_ble = std::env::var_os(ALLOW_NO_BLE_ENV).is_some_and(|v| v == "1");
    let result = (|| {
        check_hello(
            hello.api_version,
            &hello.engine_version,
            hello.ble.as_ref(),
            allow_no_ble,
        )?;
        let c = client
            .connect("fake")
            .map_err(|e| format!("device.connect: {e}"))?;
        if c.state != "connected" {
            return Err(format!("fake transport state {:?}", c.state));
        }
        Ok(())
    })();
    client.shutdown();
    result
}

pub fn run() -> i32 {
    let mut r = Report::default();
    match exec(&mut r) {
        Ok(()) => r.ok = true,
        Err(e) => r.error = Some(e),
    }
    let text = report_json(&r).to_string();
    eprintln!("{text}");
    if let Some(path) = std::env::var_os(REPORT_ENV) {
        let _ = std::fs::write(path, &text);
    }
    if r.ok {
        0
    } else {
        1
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const KEYS: [&str; 11] = [
        "ok",
        "error",
        "engine_source",
        "engine_path",
        "extracted",
        "extract_ms",
        "hello_ms",
        "api_version",
        "engine_version",
        "ble_available",
        "ble_backend",
    ];

    #[test]
    fn empty_report_has_every_key() {
        let v = report_json(&Report::default());
        for k in KEYS {
            assert!(v.get(k).is_some(), "missing {k}");
        }
        assert_eq!(v["ok"], false);
    }

    #[test]
    fn failed_report_carries_error() {
        let r = Report {
            error: Some("boom".into()),
            ..Report::default()
        };
        let v = report_json(&r);
        assert_eq!(v["ok"], false);
        assert_eq!(v["error"], "boom");
    }

    #[test]
    fn full_report_roundtrip() {
        let r = Report {
            ok: true,
            engine_source: Some("embedded".into()),
            engine_path: Some("p".into()),
            extracted: Some(true),
            extract_ms: Some(12),
            hello_ms: Some(150),
            api_version: Some(2),
            engine_version: Some("0.1.1".into()),
            error: None,
            ble_available: Some(true),
            ble_backend: Some("bluezdbus".into()),
        };
        let v = report_json(&r);
        assert_eq!(v["ble_available"], true);
        assert_eq!(v["ble_backend"], "bluezdbus");
        assert_eq!(v["engine_source"], "embedded");
        assert_eq!(v["extracted"], true);
        assert_eq!(v["api_version"], 2);
        assert!(v["error"].is_null());
    }

    fn ble(ok: bool) -> BleInfo {
        BleInfo {
            available: ok,
            backend: ok.then(|| "bluezdbus".to_string()),
            error: (!ok).then(|| "No module named bleak".to_string()),
        }
    }

    #[test]
    fn hello_checks_api_version_and_bluetooth() {
        assert!(check_hello(2, "0.2.0", Some(&ble(true)), false).is_ok());
        assert!(check_hello(1, "0.2.0", Some(&ble(true)), false).is_err());
        assert!(check_hello(2, " ", Some(&ble(true)), false).is_err());
        let e = check_hello(2, "0.2.0", Some(&ble(false)), false).unwrap_err();
        assert!(e.contains("No module named bleak"), "{e}");
        assert!(check_hello(2, "0.2.0", None, false).is_err());
        // local dev engines without the extra
        assert!(check_hello(2, "0.2.0", Some(&ble(false)), true).is_ok());
    }
}
