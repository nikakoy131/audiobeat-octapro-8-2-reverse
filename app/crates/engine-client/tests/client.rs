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
    assert_eq!(c.hello().api_version, 2);
    let r = c.call("test.echo", json!({"a": 1})).unwrap();
    assert_eq!(r, json!({"a": 1}));
    c.shutdown();
}

#[test]
fn api_version_mismatch_is_refused() {
    let err = EngineClient::spawn(cfg().env("FAKE_API", "1"))
        .err()
        .unwrap();
    match err {
        Error::ApiMismatch { expected, got } => assert_eq!((expected, got), (2, 1)),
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

fn gain(i: i32) -> serde_json::Value {
    json!({"ch": 2, "db": f64::from(i) * 0.1})
}

/// Collect events until `pred` matches one or the time is up.
fn wait_for(rx: &Receiver<Event>, secs: u64, pred: impl Fn(&Event) -> bool) -> Vec<Event> {
    let end = Instant::now() + Duration::from_secs(secs);
    let mut seen = Vec::new();
    while let Some(left) = end.checked_duration_since(Instant::now()) {
        match rx.recv_timeout(left) {
            Ok(e) => {
                let hit = pred(&e);
                seen.push(e);
                if hit {
                    break;
                }
            }
            Err(_) => break,
        }
    }
    seen
}

fn is_state(e: &Event, key: &str, state: &str) -> bool {
    matches!(e, Event::WriteState { key: k, state: s, .. } if k == key && s == state)
}

#[test]
fn a_slow_engine_never_sees_more_than_one_write_in_flight_per_key() {
    let (c, rx) = EngineClient::spawn(cfg().arg("--latency-ms").arg("120")).unwrap();
    for i in 0..100 {
        c.write_coalesced("channel.set_gain", "gain:2", gain(i));
        std::thread::sleep(Duration::from_millis(2));
    }
    let seen = wait_for(&rx, 10, |e| is_state(e, "gain:2", "applied"));
    assert!(
        seen.iter().any(|e| is_state(e, "gain:2", "applied")),
        "{seen:?}"
    );
    let stats = c.call("test.stats", json!({})).unwrap();
    assert_eq!(stats["max_outstanding"]["channel.set_gain:2"], 1);
    // the final value is the last one the engine saw
    assert_eq!(stats["last"]["channel.set_gain:2"]["db"], 9.9);
    let n = stats["received"]["channel.set_gain:2"].as_u64().unwrap();
    assert!(n <= 4, "100 values at 120 ms latency sent {n} writes");
    c.shutdown();
}

#[test]
fn write_state_goes_pending_then_applied_with_a_count() {
    let (c, rx) = EngineClient::spawn(cfg().arg("--latency-ms").arg("50")).unwrap();
    c.write_coalesced("channel.set_gain", "gain:2", gain(1));
    c.write_coalesced("master.set_volume", "master", json!({"db": -3.0}));
    let seen = wait_for(&rx, 5, |e| is_state(e, "master", "applied"));
    let states: Vec<(String, String, usize)> = seen
        .iter()
        .filter_map(|e| match e {
            Event::WriteState {
                key,
                state,
                pending_count,
                ..
            } => Some((key.clone(), state.clone(), *pending_count)),
            _ => None,
        })
        .collect();
    assert_eq!(states[0], ("gain:2".into(), "pending".into(), 1));
    assert_eq!(states[1], ("master".into(), "pending".into(), 2));
    assert!(states.iter().any(|s| s.1 == "applied"));
    c.shutdown();
}

#[test]
fn retryable_failure_is_retried_and_applies() {
    let (c, rx) = EngineClient::spawn(cfg().arg("--drop-every").arg("2")).unwrap();
    c.write_coalesced("channel.set_gain", "gain:1", json!({"ch": 1, "db": -1.0}));
    wait_for(&rx, 5, |e| is_state(e, "gain:1", "applied"));
    // the 2nd write request is answered TIMEOUT, the client re-sends it
    c.write_coalesced("channel.set_gain", "gain:2", json!({"ch": 2, "db": -2.0}));
    let seen = wait_for(&rx, 5, |e| is_state(e, "gain:2", "applied"));
    assert!(
        seen.iter().any(|e| is_state(e, "gain:2", "applied")),
        "{seen:?}"
    );
    let stats = c.call("test.stats", json!({})).unwrap();
    assert_eq!(stats["received"]["channel.set_gain:2"], 2);
    c.shutdown();
}

#[test]
fn link_loss_keeps_the_value_and_resume_replays_it() {
    let (c, rx) = EngineClient::spawn(cfg().arg("--latency-ms").arg("300")).unwrap();
    c.write_coalesced("channel.set_gain", "gain:2", gain(5));
    c.call("test.disconnect", json!({})).unwrap();
    let seen = wait_for(&rx, 5, |e| is_state(e, "gain:2", "waiting"));
    assert!(
        seen.iter().any(|e| is_state(e, "gain:2", "waiting")),
        "{seen:?}"
    );
    assert_eq!(c.pending_count(), 1);
    c.write_resume();
    let seen = wait_for(&rx, 5, |e| is_state(e, "gain:2", "applied"));
    assert!(
        seen.iter().any(|e| is_state(e, "gain:2", "applied")),
        "{seen:?}"
    );
    assert_eq!(c.pending_count(), 0);
    c.shutdown();
}

#[test]
fn user_drop_reports_dropped_and_forgets() {
    let (c, rx) = EngineClient::spawn(cfg().arg("--latency-ms").arg("300")).unwrap();
    c.write_coalesced("master.set_volume", "master", json!({"db": -4.0}));
    c.write_drop();
    let seen = wait_for(&rx, 3, |e| is_state(e, "master", "dropped"));
    assert!(
        seen.iter().any(|e| is_state(e, "master", "dropped")),
        "{seen:?}"
    );
    assert_eq!(c.pending_count(), 0);
    c.shutdown();
}

#[test]
fn device_reads_have_no_per_request_timeout_but_local_methods_do() {
    // local methods keep the (shortened) 300 ms class; a 800 ms read must not time out
    let mut config = cfg().arg("--latency-ms").arg("800");
    config.request_timeout = Duration::from_millis(300);
    let (c, _rx) = EngineClient::spawn(config).unwrap();
    let r = c.call("channel.read", json!({"ch": 4})).unwrap();
    assert_eq!(r["ch"], 4);
    c.shutdown();
}

#[test]
fn a_read_queued_behind_many_writes_does_not_time_out() {
    let mut config = cfg().arg("--latency-ms").arg("100");
    config.request_timeout = Duration::from_millis(300);
    let (c, _rx) = EngineClient::spawn(config).unwrap();
    for ch in 1..=12 {
        c.write_coalesced(
            "channel.set_gain",
            &format!("gain:{ch}"),
            json!({"ch": ch, "db": -1.0}),
        );
    }
    // answered after about 1.3 s, far past the 300 ms local class
    let r = c.call("channel.read", json!({"ch": 3})).unwrap();
    assert_eq!(r["ch"], 3);
    c.shutdown();
}

#[test]
fn connect_and_scan_use_their_own_timeout_classes() {
    let mut config = cfg().arg("--latency-ms").arg("600");
    config.request_timeout = Duration::from_millis(200);
    config.connect_timeout = Duration::from_millis(300);
    let (c, _rx) = EngineClient::spawn(config).unwrap();
    // device.connect: 300 ms class, the engine needs 600 ms
    assert!(matches!(
        c.call("device.connect", json!({"transport": "ble"})),
        Err(Error::Timeout(_))
    ));
    c.shutdown();
}

#[test]
fn a_silent_engine_is_detected_by_the_watchdog_and_restarted() {
    let mut config = cfg();
    config.silence_timeout = Duration::from_millis(600);
    let (c, rx) = EngineClient::spawn(config).unwrap();
    let t0 = Instant::now();
    let err = c.call("test.silent", json!({})).unwrap_err();
    assert!(matches!(err, Error::EngineExited), "{err:?}");
    assert!(t0.elapsed() < Duration::from_secs(5));
    let ev = wait_for(&rx, 5, |e| matches!(e, Event::Restarted));
    assert!(
        ev.iter()
            .any(|e| matches!(e, Event::EngineExited { restarting: true })),
        "{ev:?}"
    );
    assert!(ev.iter().any(|e| matches!(e, Event::Restarted)));
    assert_eq!(c.call("test.echo", json!(1)).unwrap(), json!(1));
    c.shutdown();
}

#[test]
fn a_slow_but_chatty_engine_never_trips_the_watchdog() {
    let mut config = cfg()
        .arg("--latency-ms")
        .arg("1500")
        .arg("--chatty-ms")
        .arg("100");
    config.silence_timeout = Duration::from_millis(500);
    let (c, rx) = EngineClient::spawn(config).unwrap();
    let r = c.call("channel.read", json!({"ch": 1})).unwrap();
    assert_eq!(r["ch"], 1);
    let seen: Vec<Event> = rx.try_iter().collect();
    assert!(
        !seen.iter().any(|e| matches!(e, Event::EngineExited { .. })),
        "{seen:?}"
    );
    assert!(seen
        .iter()
        .any(|e| matches!(e, Event::Link(l) if l.level == "slow")));
    c.shutdown();
}

#[test]
fn link_events_and_typed_stats_log_and_cancel() {
    let (c, rx) = EngineClient::spawn(cfg()).unwrap();
    c.call("test.link", json!({})).unwrap();
    let ev = wait_for(&rx, 3, |e| matches!(e, Event::Link(_)));
    match ev.last().unwrap() {
        Event::Link(l) => {
            assert_eq!(l.level, "very_slow");
            assert_eq!(l.rtt_ms, Some(3000.0));
            assert_eq!(l.op.samples, 4);
            assert!(l.mtu_low && l.simulated);
            assert_eq!(l.queue_depth, 2);
        }
        other => panic!("{other:?}"),
    }
    assert_eq!(c.link_stats().unwrap().level, "good");
    assert_eq!(
        c.link_log(300).unwrap(),
        vec!["a".to_string(), "b".to_string()]
    );
    assert_eq!(c.cancel(&[7, 8]).unwrap(), vec![7, 8]);
    assert!(c.cancel_tags(&["nothing".to_string()]).unwrap().is_empty());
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

#[test]
fn link_stats_keep_the_outage_counters_of_the_engine() {
    use engine_client::types::LinkStats;
    let v = serde_json::json!({
        "transport": "ble-sim", "level": "good", "level_class": "op", "rtt_ms": 300.0,
        "in_flight_ms": null, "queue_depth": 0, "timeout_ms": 8000.0, "heartbeat_interval_ms": 3000.0,
        "timeouts_total": 0, "stale_frames": 0, "reconnects": 2, "mtu": 185, "mtu_low": false,
        "simulated": true,
        "conn": {"disconnects": 3, "reconnects": 2, "avg_reconnect_s": 2.9, "longest_outage_s": 3.1,
                 "uptime_s": 12.0,
                 "last": {"cause": "os_disconnect", "uptime_s": 19.4, "rtt_ms": 419, "reconnect_s": 2.9}}
    });
    let s: LinkStats = serde_json::from_value(v.clone()).unwrap();
    let c = s.conn.clone().expect("conn parsed");
    assert_eq!((c.disconnects, c.reconnects), (3, 2));
    assert_eq!(c.last.unwrap().cause, "os_disconnect");
    // and it goes back out to the UI
    let out = serde_json::to_value(&s).unwrap();
    assert_eq!(out["conn"]["disconnects"], 3);
    // an api-2 engine without the field still parses
    let mut old = v;
    old.as_object_mut().unwrap().remove("conn");
    assert!(serde_json::from_value::<LinkStats>(old)
        .unwrap()
        .conn
        .is_none());
}
