//! Client for the octapro engine sidecar (contracts/engine-api.md, api_version 2).
//!
//! Spawns the engine, speaks JSON-RPC over its stdin/stdout, pairs replies with request ids
//! while events interleave, applies per-request timeouts, restarts the engine once if it dies,
//! and coalesces rapid keyed writes (`write_coalesced`).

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
    pub request_timeout: Duration,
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

struct Io {
    child: Child,
    stdin: ChildStdin,
}

struct Shared {
    cfg: ClientConfig,
    io: Mutex<Option<Io>>,
    pending: Mutex<HashMap<u64, Sender<Reply>>>,
    next_id: AtomicU64,
    events: Mutex<Sender<Event>>,
    restarts: AtomicU32,
    shutting_down: AtomicBool,
    hello: Mutex<Option<Hello>>,
    coalescer: Mutex<coalesce::Coalescer<(String, Value)>>,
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
            match rpc::decode_line(&line) {
                Some(rpc::Incoming::Reply { id, result }) => {
                    if let Some(tx) = self.pending.lock().unwrap().remove(&id) {
                        let _ = tx.send(result.map_err(|f| Error::Rpc {
                            code: f.code,
                            message: f.message,
                            data: f.data,
                        }));
                    }
                }
                Some(rpc::Incoming::Event { method, params }) => {
                    self.emit(parse_event(method, params))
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
        for (_, tx) in self.pending.lock().unwrap().drain() {
            let _ = tx.send(Err(Error::EngineExited));
        }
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
        let id = self.next_id.fetch_add(1, Ordering::SeqCst);
        let (tx, rx) = channel();
        self.pending.lock().unwrap().insert(id, tx);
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
        Ok((id, rx))
    }

    fn call(&self, method: &str, params: Value, timeout: Duration) -> Result<Value, Error> {
        let (id, rx) = self.send_request(method, &params)?;
        match rx.recv_timeout(timeout) {
            Ok(r) => r,
            Err(_) => {
                self.pending.lock().unwrap().remove(&id);
                Err(Error::Timeout(method.to_string()))
            }
        }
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

    pub fn call(&self, method: &str, params: Value) -> Result<Value, Error> {
        self.shared
            .call(method, params, self.shared.cfg.request_timeout)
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

    /// Latest-wins, at most one send per interval per `key` (`eq:<ch>:<band>`, `gain:<ch>`,
    /// `master`, `delay:<ch>`, `hpf:<ch>`, `lpf:<ch>`); never blocks on the engine.
    pub fn write_coalesced(&self, method: &str, key: &str, params: Value) {
        let now = Instant::now();
        let send = self.shared.coalescer.lock().unwrap().submit(
            key.to_string(),
            (method.to_string(), params),
            now,
        );
        if let Some((m, p)) = send {
            self.fire(&m, &p);
        }
    }

    /// Send the held final value of `key` now and wait for the engine's reply;
    /// `None` when nothing was pending.
    pub fn flush(&self, key: &str) -> Result<Option<Value>, Error> {
        let held = self
            .shared
            .coalescer
            .lock()
            .unwrap()
            .flush(key.to_string(), Instant::now());
        match held {
            None => Ok(None),
            Some((m, p)) => Ok(Some(self.call(&m, p)?)),
        }
    }

    /// Discard every held write (the device went away; nothing is replayed after reconnect).
    pub fn drop_pending(&self) {
        self.shared.coalescer.lock().unwrap().drop_pending();
    }

    /// Send without waiting; the reply (or error) is dropped.
    fn fire(&self, method: &str, params: &Value) {
        let _ = self.shared.send_request(method, params);
    }

    fn start_coalesce_timer(&self) {
        let weak = Arc::downgrade(&self.shared);
        thread::spawn(move || loop {
            thread::sleep(Duration::from_millis(8));
            let Some(shared) = weak.upgrade() else { return };
            if shared.shutting_down.load(Ordering::SeqCst) {
                return;
            }
            let due = shared.coalescer.lock().unwrap().poll(Instant::now());
            for (_, (m, p)) in due {
                let _ = shared.send_request(&m, &p);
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
