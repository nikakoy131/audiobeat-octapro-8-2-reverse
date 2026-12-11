//! Engine client against the scripted `fake-engine` binary.

use engine_client::{resolve_engine_path, ClientConfig, EngineClient, Error, Event};
use serde_json::json;
use std::path::Path;
use std::sync::mpsc::Receiver;
use std::time::{Duration, Instant};

fn cfg() -> ClientConfig {
    ClientConfig::new(env!("CARGO_BIN_EXE_fake-engine"))
}

fn drain(rx: &Receiver<Event>, want: usize) -> Vec<Event> {
    let mut v = Vec::new();
    while v.len() < want {
        match rx.recv_timeout(Duration::from_secs(5)) {
            Ok(e) => v.push(e),
            Err(_) => break,
        }
    }
    v
}

#[test]
fn hello_and_echo() {
    let (c, _rx) = EngineClient::spawn(cfg()).unwrap();
    assert_eq!(c.hello().api_version, 1);
    let r = c.call("test.echo", json!({"a": 1})).unwrap();
    assert_eq!(r, json!({"a": 1}));
    c.shutdown();
}

#[test]
fn api_version_mismatch_is_refused() {
    let err = EngineClient::spawn(cfg().env("FAKE_API", "2"))
        .err()
        .unwrap();
    match err {
        Error::ApiMismatch { expected, got } => assert_eq!((expected, got), (1, 2)),
        other => panic!("unexpected {other:?}"),
    }
}

#[test]
fn unknown_method_is_an_rpc_error() {
    let (c, _rx) = EngineClient::spawn(cfg()).unwrap();
    match c.call("nope", json!({})) {
        Err(Error::Rpc { code, .. }) => assert_eq!(code, -32601),
        other => panic!("unexpected {other:?}"),
    }
    c.shutdown();
}

#[test]
fn replies_are_paired_with_ids_while_events_interleave() {
    let (c, rx) = EngineClient::spawn(cfg()).unwrap();
    let r = c.call("test.events", json!({})).unwrap();
    assert_eq!(r, json!({"ok": true}));
    let ev = drain(&rx, 2);
    assert!(matches!(&ev[0], Event::Connection(e) if e.state == "connecting"));
    assert!(matches!(&ev[1], Event::Knob(k) if k.knob_step == 18 && k.source_name == "usb_audio"));
    c.shutdown();
}

#[test]
fn per_request_timeout() {
    let (c, _rx) = EngineClient::spawn(cfg()).unwrap();
    let t0 = Instant::now();
    let err = c
        .call_timeout("test.silent", json!({}), Duration::from_millis(200))
        .unwrap_err();
    assert!(matches!(err, Error::Timeout(_)));
    assert!(t0.elapsed() < Duration::from_secs(2));
    // the client is still usable afterwards
    assert_eq!(c.call("test.echo", json!(1)).unwrap(), json!(1));
    c.shutdown();
}

#[test]
fn non_json_stdout_line_is_ignored_and_logged() {
    let (c, rx) = EngineClient::spawn(cfg()).unwrap();
    assert_eq!(
        c.call("test.noise", json!({})).unwrap(),
        json!({"ok": true})
    );
    let ev = drain(&rx, 1);
    assert!(matches!(&ev[0], Event::Diag(l) if l.contains("not json")));
    c.shutdown();
}

#[test]
fn engine_exit_restarts_once_then_stays_down() {
    let (c, rx) = EngineClient::spawn(cfg()).unwrap();
    let err = c.call("test.exit", json!({})).unwrap_err();
    assert!(matches!(err, Error::EngineExited));
    let ev = drain(&rx, 2);
    assert!(matches!(ev[0], Event::EngineExited { restarting: true }));
    assert!(matches!(ev[1], Event::Restarted));
    assert_eq!(c.call("test.echo", json!(7)).unwrap(), json!(7));
    // second exit: no restart
    let err = c.call("test.exit", json!({})).unwrap_err();
    assert!(matches!(err, Error::EngineExited));
    let ev = drain(&rx, 1);
    assert!(matches!(ev[0], Event::EngineExited { restarting: false }));
    assert!(matches!(
        c.call("test.echo", json!(1)),
        Err(Error::EngineExited)
    ));
    c.shutdown();
}

#[test]
fn shutdown_is_quick_when_the_engine_cooperates() {
    let (c, _rx) = EngineClient::spawn(cfg()).unwrap();
    let t0 = Instant::now();
    c.shutdown();
    assert!(t0.elapsed() < Duration::from_millis(1500));
}

#[test]
fn shutdown_kills_a_stuck_engine_after_two_seconds() {
    let (c, _rx) = EngineClient::spawn(cfg().env("FAKE_IGNORE_SHUTDOWN", "1")).unwrap();
    let t0 = Instant::now();
    c.shutdown();
    let el = t0.elapsed();
    assert!(el >= Duration::from_millis(1900), "{el:?}");
    assert!(el < Duration::from_secs(5), "{el:?}");
    assert!(matches!(
        c.call("test.echo", json!(1)),
        Err(Error::EngineExited)
    ));
}

#[test]
fn coalesced_write_sends_first_and_flushes_last_value() {
    let (c, _rx) = EngineClient::spawn(cfg()).unwrap();
    for i in 0..20 {
        let p = json!({"ch": 1, "band": 12, "freq_hz": 1000.0, "gain_db": f64::from(i) * 0.1,
            "q": 1.0});
        c.write_coalesced("eq.set_band", "eq:1:12", p);
    }
    let r = c.flush("eq:1:12").unwrap().expect("pending value");
    assert!((r["applied"]["gain_db"].as_f64().unwrap() - 1.9).abs() < 1e-9);
    assert!(c.flush("eq:1:12").unwrap().is_none());
    c.shutdown();
}

#[test]
fn drop_pending_discards_the_held_value() {
    let (c, _rx) = EngineClient::spawn(cfg()).unwrap();
    for i in 0..5 {
        c.write_coalesced("master.set_volume", "master", json!({"db": f64::from(i)}));
    }
    c.drop_pending();
    assert!(c.flush("master").unwrap().is_none());
    c.shutdown();
}

#[test]
fn engine_path_resolution() {
    let exe_dir = Path::new("/opt/app");
    assert_eq!(
        resolve_engine_path(Some("/x/engine".into()), exe_dir),
        Path::new("/x/engine")
    );
    let p = resolve_engine_path(None, exe_dir);
    let name = if cfg!(windows) {
        "octapro-engine.exe"
    } else {
        "octapro-engine"
    };
    assert_eq!(p, exe_dir.join("engine").join(name));
}
