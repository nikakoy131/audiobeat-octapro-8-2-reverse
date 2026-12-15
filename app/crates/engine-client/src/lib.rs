//! Client for the octapro engine sidecar (contracts/engine-api.md, api_version 2).
//!
//! Spawns the engine, speaks JSON-RPC over its stdin/stdout, pairs replies with request ids
//! while events interleave, applies per-method timeout classes (engine-local methods 5 s,
//! `device.connect` 60 s, `ble.scan` seconds + 10 s, other device methods none: they may wait
//! behind many writes on a slow link) plus an engine-silence watchdog, restarts the engine once
//! if it dies, and sends rapid keyed writes reply-driven (`write_coalesced`, one in flight per
//! key, retry, replay after a link loss; feature 007).

pub mod coalesce;
pub mod process;
pub mod rpc;
pub mod types;
pub mod unpack;

use std::collections::HashMap;
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin};
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicU64, Ordering};
use std::sync::mpsc::{channel, Receiver, Sender};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use serde_json::{json, Value};

pub use process::{default_engine_path, resolve_engine_path};
pub use types::*;

pub const API_VERSION: u64 = 2;

#[derive(Debug, thiserror::Error)]
pub enum Error {
    #[error("cannot start the engine: {0}")]
    Spawn(#[from] std::io::Error),
    #[error("engine api version mismatch: app expects {expected}, engine speaks {got}")]
    ApiMismatch { expected: u64, got: u64 },
    #[error("no reply to {0} in time")]
    Timeout(String),
    #[error("the engine is not running")]
    EngineExited,
    #[error("engine error {code} {message}")]
    Rpc {
        code: i64,
        message: String,
        data: Option<Value>,
    },
    #[error("unexpected reply shape: {0}")]
    Shape(#[from] serde_json::Error),
}

/// Everything the engine (or this client) reports asynchronously.
#[derive(Debug, Clone, PartialEq)]
pub enum Event {
    Connection(ConnectionEvent),
    Knob(KnobEvent),
    Log(LogEvent),
    /// `event.link`: link quality (levels, round trips, queue depth).
    Link(Box<LinkStats>),
    /// State of a coalesced write key.
    WriteState {
        key: String,
        state: String,
        pending_count: usize,
        error: Option<String>,
    },
    Other {
        method: String,
        params: Value,
    },
    /// A non-protocol line on stdout or a line on stderr (diagnostics only).
    Diag(String),
    /// The engine process ended; `restarting` tells whether a restart follows.
    EngineExited {
        restarting: bool,
    },
    /// The engine was restarted after an exit; the caller must reconnect the device.
    Restarted,
}

#[derive(Clone)]
pub struct ClientConfig {
    pub program: PathBuf,
    pub args: Vec<String>,
    pub envs: Vec<(String, String)>,
    /// Timeout of engine-local methods (and of `engine.hello`).
    pub request_timeout: Duration,
    /// `device.connect`.
    pub connect_timeout: Duration,
    /// No line at all from the engine for this long while a request is outstanding = hung.
    pub silence_timeout: Duration,
    pub shutdown_grace: Duration,
    pub coalesce_interval: Duration,
    pub restart_once: bool,
}

impl ClientConfig {
    pub fn new(program: impl Into<PathBuf>) -> Self {
        Self {
            program: program.into(),
            args: Vec::new(),
            envs: Vec::new(),
            request_timeout: Duration::from_secs(5),
            connect_timeout: Duration::from_secs(60),
            silence_timeout: Duration::from_secs(30),
            shutdown_grace: Duration::from_secs(2),
            coalesce_interval: Duration::from_millis(33),
            restart_once: true,
        }
    }

    pub fn env(mut self, k: &str, v: &str) -> Self {
        self.envs.push((k.to_string(), v.to_string()));
        self
    }

    pub fn arg(mut self, a: &str) -> Self {
        self.args.push(a.to_string());
        self
    }
}

type Reply = Result<Value, Error>;

/// Who waits for a reply: a blocking caller or a coalesced write.
enum Waiter {
    Call(Sender<Reply>),
    Write { key: String, seq: u64 },
}

type WriteValue = (String, Value);

/// Engine-local methods: answered at once, never queued behind the amp (contracts/engine-api.md).
fn is_local(method: &str) -> bool {
    matches!(
        method,
        "engine.hello"
            | "engine.shutdown"
            | "device.status"
            | "link.stats"
            | "link.log"
            | "settings.get"
            | "settings.set"
            | "requests.cancel"
            | "events.subscribe"
    )
}

/// Timeout class of a method (`None` = wait; the silence watchdog guards the engine).
fn timeout_for(cfg: &ClientConfig, method: &str, params: &Value) -> Option<Duration> {
    match method {
        "device.connect" => Some(cfg.connect_timeout),
        "ble.scan" => {
            let secs = params.get("seconds").and_then(Value::as_f64).unwrap_or(6.0);
            Some(Duration::from_secs_f64(secs.clamp(1.0, 30.0) + 10.0))
        }
        m if is_local(m) => Some(cfg.request_timeout),
        _ => None,
    }
}

fn outcome_of(r: &Reply) -> coalesce::Outcome {
    use coalesce::Outcome;
    match r {
        Ok(_) => Outcome::Ok,
        Err(Error::Rpc { code, message, .. }) => match code {
            -32003 | -32006 => Outcome::Retryable(message.clone()),
            -32001 => Outcome::NotConnected,
            _ => Outcome::Fatal(message.clone()),
        },
        Err(Error::EngineExited) => Outcome::NotConnected,
        Err(e) => Outcome::Retryable(e.to_string()),
    }
}

struct Io {
    child: Child,
    stdin: ChildStdin,
}

struct Shared {
    cfg: ClientConfig,
    io: Mutex<Option<Io>>,
    pending: Mutex<HashMap<u64, Waiter>>,
    tags: Mutex<HashMap<String, u64>>,
    last_line: Mutex<Instant>,
    next_id: AtomicU64,
    events: Mutex<Sender<Event>>,
    restarts: AtomicU32,
    shutting_down: AtomicBool,
    hello: Mutex<Option<Hello>>,
    coalescer: Mutex<coalesce::Coalescer<WriteValue>>,
}

#[derive(Clone)]
pub struct EngineClient {
    shared: Arc<Shared>,
}

impl Shared {
    fn emit(&self, e: Event) {
        let _ = self.events.lock().unwrap().send(e);
    }

    /// Start the process and its reader threads; does not talk to it.
    fn start_process(self: &Arc<Self>) -> Result<(), Error> {
        let sp = process::spawn(&self.cfg)?;
        *self.io.lock().unwrap() = Some(Io {
            child: sp.child,
            stdin: sp.stdin,
        });
        let me = Arc::clone(self);
        thread::spawn(move || me.read_stdout(sp.stdout));
        let me = Arc::clone(self);
        thread::spawn(move || {
            for line in BufReader::new(sp.stderr).lines().map_while(Result::ok) {
                me.emit(Event::Diag(line));
            }
        });
        Ok(())
    }

    fn read_stdout(self: Arc<Self>, out: std::process::ChildStdout) {
        for line in BufReader::new(out).lines().map_while(Result::ok) {
            *self.last_line.lock().unwrap() = Instant::now();
            match rpc::decode_line(&line) {
                Some(rpc::Incoming::Reply { id, result }) => {
                    let waiter = self.pending.lock().unwrap().remove(&id);
                    self.tags.lock().unwrap().retain(|_, v| *v != id);
                    let reply: Reply = result.map_err(|f| Error::Rpc {
                        code: f.code,
                        message: f.message,
                        data: f.data,
                    });
                    match waiter {
                        Some(Waiter::Call(tx)) => {
                            let _ = tx.send(reply);
                        }
                        Some(Waiter::Write { key, seq }) => self.write_reply(&key, seq, &reply),
                        None => {}
                    }
                }
                Some(rpc::Incoming::Event { method, params }) => {
                    let ev = parse_event(method, params);
                    if matches!(&ev, Event::Connection(c) if c.state == "disconnected") {
                        self.write_lost();
                    }
                    self.emit(ev);
                }
                None => self.emit(Event::Diag(line)),
            }
        }
        self.on_exit();
    }

    fn on_exit(self: &Arc<Self>) {
        if let Some(mut io) = self.io.lock().unwrap().take() {
            let _ = io.child.wait();
        }
        let waiters: Vec<Waiter> = self
            .pending
            .lock()
            .unwrap()
            .drain()
            .map(|(_, w)| w)
            .collect();
        self.tags.lock().unwrap().clear();
        for w in waiters {
            match w {
                Waiter::Call(tx) => {
                    let _ = tx.send(Err(Error::EngineExited));
                }
                Waiter::Write { key, seq } => {
                    self.write_reply(&key, seq, &Err(Error::EngineExited))
                }
            }
        }
        self.write_lost();
        if self.shutting_down.load(Ordering::SeqCst) {
            return;
        }
        let restart = self.cfg.restart_once && self.restarts.fetch_add(1, Ordering::SeqCst) == 0;
        self.emit(Event::EngineExited {
            restarting: restart,
        });
        if !restart {
            return;
        }
        let ok = self.start_process().is_ok() && self.handshake().is_ok();
        if ok {
            self.emit(Event::Restarted);
        } else {
            self.emit(Event::EngineExited { restarting: false });
        }
    }

    fn handshake(self: &Arc<Self>) -> Result<Hello, Error> {
        let v = self.call("engine.hello", json!({}), self.cfg.request_timeout)?;
        let hello: Hello = serde_json::from_value(v)?;
        if hello.api_version != API_VERSION {
            self.kill();
            return Err(Error::ApiMismatch {
                expected: API_VERSION,
                got: hello.api_version,
            });
        }
        *self.hello.lock().unwrap() = Some(hello.clone());
        Ok(hello)
    }

    fn send_request(&self, method: &str, params: &Value) -> Result<(u64, Receiver<Reply>), Error> {
        let (tx, rx) = channel();
        let id = self.send_waiter(method, params, Waiter::Call(tx))?;
        Ok((id, rx))
    }

    fn send_waiter(&self, method: &str, params: &Value, waiter: Waiter) -> Result<u64, Error> {
        let id = self.next_id.fetch_add(1, Ordering::SeqCst);
        {
            let mut p = self.pending.lock().unwrap();
            if p.is_empty() {
                // the silence clock counts from the first outstanding request
                *self.last_line.lock().unwrap() = Instant::now();
            }
            p.insert(id, waiter);
        }
        let line = rpc::encode_request(id, method, params);
        let mut io = self.io.lock().unwrap();
        let written = match io.as_mut() {
            Some(io) => io
                .stdin
                .write_all(line.as_bytes())
                .and_then(|()| io.stdin.flush())
                .is_ok(),
            None => false,
        };
        drop(io);
        if !written {
            self.pending.lock().unwrap().remove(&id);
            return Err(Error::EngineExited);
        }
        Ok(id)
    }

    fn call(&self, method: &str, params: Value, timeout: Duration) -> Result<Value, Error> {
        self.call_opt(method, params, Some(timeout), None)
    }

    fn call_opt(
        &self,
        method: &str,
        params: Value,
        timeout: Option<Duration>,
        tag: Option<&str>,
    ) -> Result<Value, Error> {
        let (id, rx) = self.send_request(method, &params)?;
        if let Some(t) = tag {
            self.tags.lock().unwrap().insert(t.to_string(), id);
        }
        let reply = match timeout {
            Some(t) => rx.recv_timeout(t).map_err(|_| ()),
            None => rx.recv().map_err(|_| ()),
        };
        match reply {
            Ok(r) => r,
            Err(()) => {
                self.pending.lock().unwrap().remove(&id);
                self.tags.lock().unwrap().retain(|_, v| *v != id);
                Err(if timeout.is_some() {
                    Error::Timeout(method.to_string())
                } else {
                    Error::EngineExited
                })
            }
        }
    }

    // ---- coalesced writes ------------------------------------------------------------------

    fn emit_state(&self, key: &str, state: coalesce::WriteState, error: Option<String>) {
        let pending_count = self.coalescer.lock().unwrap().pending_count();
        self.emit(Event::WriteState {
            key: key.to_string(),
            state: state.as_str().to_string(),
            pending_count,
            error,
        });
    }

    /// Execute the actions the coalescer returned (sends and state events), outside its lock.
    fn run_actions(self: &Arc<Self>, actions: Vec<coalesce::Action<WriteValue>>) {
        for a in actions {
            match a {
                coalesce::Action::State { key, state, error } => {
                    self.emit_state(&key, state, error)
                }
                coalesce::Action::Send {
                    key,
                    seq,
                    value: (method, params),
                } => {
                    let w = Waiter::Write {
                        key: key.clone(),
                        seq,
                    };
                    if self.send_waiter(&method, &params, w).is_err() {
                        self.write_reply(&key, seq, &Err(Error::EngineExited));
                    }
                }
            }
        }
    }

    fn write_reply(self: &Arc<Self>, key: &str, seq: u64, reply: &Reply) {
        let actions =
            self.coalescer
                .lock()
                .unwrap()
                .on_reply(key, seq, outcome_of(reply), Instant::now());
        self.run_actions(actions);
    }

    fn write_lost(self: &Arc<Self>) {
        let actions = self.coalescer.lock().unwrap().on_lost(Instant::now());
        self.run_actions(actions);
    }

    fn kill(&self) {
        if let Some(io) = self.io.lock().unwrap().as_mut() {
            let _ = io.child.kill();
        }
    }
}

fn parse_event(method: String, params: Value) -> Event {
    let parsed = match method.as_str() {
        "event.connection" => serde_json::from_value(params.clone()).map(Event::Connection),
        "event.knob" => serde_json::from_value(params.clone()).map(Event::Knob),
        "event.log" => serde_json::from_value(params.clone()).map(Event::Log),
        "event.link" => serde_json::from_value(params.clone()).map(|l| Event::Link(Box::new(l))),
        _ => return Event::Other { method, params },
    };
    parsed.unwrap_or(Event::Other { method, params })
}

impl EngineClient {
    /// Start the engine, check `api_version` and return the client plus its event stream.
    pub fn spawn(cfg: ClientConfig) -> Result<(Self, Receiver<Event>), Error> {
        let (tx, rx) = channel();
        let interval = cfg.coalesce_interval;
        let shared = Arc::new(Shared {
            cfg,
            io: Mutex::new(None),
            pending: Mutex::new(HashMap::new()),
            tags: Mutex::new(HashMap::new()),
            last_line: Mutex::new(Instant::now()),
            next_id: AtomicU64::new(1),
            events: Mutex::new(tx),
            restarts: AtomicU32::new(0),
            shutting_down: AtomicBool::new(false),
            hello: Mutex::new(None),
            coalescer: Mutex::new(coalesce::Coalescer::new(interval)),
        });
        shared.start_process()?;
        shared.handshake()?;
        let client = Self { shared };
        client.start_coalesce_timer();
        client.start_watchdog();
        Ok((client, rx))
    }

    pub fn hello(&self) -> Hello {
        self.shared
            .hello
            .lock()
            .unwrap()
            .clone()
            .expect("hello after spawn")
    }

    /// Call with the method's timeout class (see the module docs).
    pub fn call(&self, method: &str, params: Value) -> Result<Value, Error> {
        let t = timeout_for(&self.shared.cfg, method, &params);
        self.shared.call_opt(method, params, t, None)
    }

    /// Like `call`, remembering `tag` so `cancel_tags` can cancel the request while queued.
    pub fn call_tagged(&self, tag: &str, method: &str, params: Value) -> Result<Value, Error> {
        let t = timeout_for(&self.shared.cfg, method, &params);
        self.shared.call_opt(method, params, t, Some(tag))
    }

    /// `requests.cancel` for the requests registered under `tags`; returns the cancelled ids.
    pub fn cancel_tags(&self, tags: &[String]) -> Result<Vec<u64>, Error> {
        let ids: Vec<u64> = {
            let t = self.shared.tags.lock().unwrap();
            tags.iter().filter_map(|k| t.get(k).copied()).collect()
        };
        if ids.is_empty() {
            return Ok(Vec::new());
        }
        self.cancel(&ids)
    }

    /// `requests.cancel {ids}`: queued requests are answered `CANCELLED` by the engine.
    pub fn cancel(&self, ids: &[u64]) -> Result<Vec<u64>, Error> {
        let v = self.call("requests.cancel", json!({"ids": ids}))?;
        Ok(serde_json::from_value(v["cancelled"].clone()).unwrap_or_default())
    }

    /// Typed `link.stats`.
    pub fn link_stats(&self) -> Result<LinkStats, Error> {
        self.call_typed("link.stats", json!({}))
    }

    /// `link.log` lines (newest last) for field reports.
    pub fn link_log(&self, max_lines: usize) -> Result<Vec<String>, Error> {
        let v = self.call("link.log", json!({"max_lines": max_lines}))?;
        Ok(serde_json::from_value(v["lines"].clone())?)
    }

    pub fn call_timeout(
        &self,
        method: &str,
        params: Value,
        timeout: Duration,
    ) -> Result<Value, Error> {
        self.shared.call(method, params, timeout)
    }

    pub fn call_typed<T: serde::de::DeserializeOwned>(
        &self,
        method: &str,
        params: Value,
    ) -> Result<T, Error> {
        Ok(serde_json::from_value(self.call(method, params)?)?)
    }

    pub fn connect(&self, transport: &str) -> Result<Connected, Error> {
        self.call_typed("device.connect", json!({"transport": transport}))
    }

    pub fn subscribe(&self, topics: &[&str]) -> Result<Value, Error> {
        self.call("events.subscribe", json!({"topics": topics}))
    }

    pub fn channel_read(&self, ch: u8) -> Result<ChannelState, Error> {
        self.call_typed("channel.read", json!({"ch": ch}))
    }

    /// Reply-driven keyed write: per key at most one request in flight, the newest value is
    /// held and sent on the reply (not sooner than the coalesce interval after the last send);
    /// retries, loss and replay follow `coalesce.rs`. Never blocks on the engine; progress is
    /// reported as `Event::WriteState`.
    pub fn write_coalesced(&self, method: &str, key: &str, params: Value) {
        let actions = self.shared.coalescer.lock().unwrap().submit(
            key.to_string(),
            (method.to_string(), params),
            Instant::now(),
        );
        self.shared.run_actions(actions);
    }

    /// Send the held value of `key` now (pointer-up, Enter, focus-out) unless one is in flight
    /// (it goes out on the reply). Does not wait for the amp.
    pub fn flush(&self, key: &str) -> Result<Option<Value>, Error> {
        let actions = self
            .shared
            .coalescer
            .lock()
            .unwrap()
            .flush(key, Instant::now());
        self.shared.run_actions(actions);
        Ok(None)
    }

    /// After a reconnect and its reads: send each waiting value once (expired ones drop).
    pub fn write_resume(&self) {
        let actions = self.shared.coalescer.lock().unwrap().resume(Instant::now());
        self.shared.run_actions(actions);
    }

    /// Forget every pending and waiting write (user disconnect).
    pub fn write_drop(&self) {
        let actions = self.shared.coalescer.lock().unwrap().drop_all();
        self.shared.run_actions(actions);
    }

    /// Number of keys pending or waiting.
    pub fn pending_count(&self) -> usize {
        self.shared.coalescer.lock().unwrap().pending_count()
    }

    fn start_coalesce_timer(&self) {
        let weak = Arc::downgrade(&self.shared);
        thread::spawn(move || loop {
            thread::sleep(Duration::from_millis(8));
            let Some(shared) = weak.upgrade() else { return };
            if shared.shutting_down.load(Ordering::SeqCst) {
                return;
            }
            let actions = shared.coalescer.lock().unwrap().poll(Instant::now());
            shared.run_actions(actions);
        });
    }

    /// Engine-silence watchdog (FR-015): no line at all from the engine for `silence_timeout`
    /// while a request is outstanding means it hung; killing it takes the restart path.
    fn start_watchdog(&self) {
        let weak = Arc::downgrade(&self.shared);
        thread::spawn(move || loop {
            let Some(shared) = weak.upgrade() else { return };
            if shared.shutting_down.load(Ordering::SeqCst) {
                return;
            }
            let limit = shared.cfg.silence_timeout;
            thread::sleep((limit / 10).clamp(Duration::from_millis(20), Duration::from_secs(1)));
            let outstanding = !shared.pending.lock().unwrap().is_empty();
            let silent = shared.last_line.lock().unwrap().elapsed();
            if outstanding && silent >= limit {
                shared.emit(Event::Diag(format!(
                    "engine silent for {} s with requests outstanding; restarting it",
                    silent.as_secs()
                )));
                *shared.last_line.lock().unwrap() = Instant::now();
                shared.kill();
            }
        });
    }

    /// Keep the device connected: once a second, when the engine reports `disconnected`
    /// (start, unplug, engine restart), connect again and subscribe to knob/connection events.
    /// Stops when the client shuts down.
    pub fn supervise(&self, transport: &str) {
        let me = self.clone();
        let transport = transport.to_string();
        thread::spawn(move || {
            while !me.shared.shutting_down.load(Ordering::SeqCst) {
                let state = me
                    .call("device.status", json!({}))
                    .ok()
                    .and_then(|v| v["state"].as_str().map(str::to_owned));
                if state.as_deref() == Some("disconnected") && me.connect(&transport).is_ok() {
                    let _ = me.subscribe(&["knob", "connection"]);
                }
                thread::sleep(Duration::from_millis(1000));
            }
        });
    }

    /// `engine.shutdown`, then kill the process if it has not exited within the grace period.
    pub fn shutdown(&self) {
        let s = &self.shared;
        if s.shutting_down.swap(true, Ordering::SeqCst) {
            return;
        }
        let _ = s.call("engine.shutdown", json!({}), s.cfg.shutdown_grace);
        let io = s.io.lock().unwrap().take();
        if let Some(mut io) = io {
            drop(io.stdin);
            let deadline = Instant::now() + s.cfg.shutdown_grace;
            loop {
                match io.child.try_wait() {
                    Ok(Some(_)) => break,
                    Ok(None) if Instant::now() < deadline => {
                        thread::sleep(Duration::from_millis(20))
                    }
                    _ => {
                        let _ = io.child.kill();
                        let _ = io.child.wait();
                        break;
                    }
                }
            }
        }
    }
}
