//! In-flight-aware coalescing of keyed writes (feature 007, FR-012 and FR-014).
//!
//! Per key at most one write is in flight. While it is, newer values replace each other in a
//! single held slot; the held value goes out when the reply arrives, but not sooner than
//! `interval` after the previous send. Retryable failures are re-sent (twice at most, a newer
//! value replaces a retry). On link loss in-flight and held values become `waiting` and are sent
//! once by `resume`, or dropped after `expiry`. Pure logic with an explicit clock; the caller
//! executes the returned actions.

use std::collections::HashMap;
use std::time::{Duration, Instant};

/// Write key, e.g. `eq:1:12`, `gain:2`, `master`, `delay:3`, `hpf:1`, `lpf:1`, `mute:4`.
pub type Key = String;

/// State reported to the UI for a key.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum WriteState {
    Pending,
    Applied,
    Failed,
    Waiting,
    Dropped,
}

impl WriteState {
    pub fn as_str(self) -> &'static str {
        match self {
            WriteState::Pending => "pending",
            WriteState::Applied => "applied",
            WriteState::Failed => "failed",
            WriteState::Waiting => "waiting",
            WriteState::Dropped => "dropped",
        }
    }
}

/// How a reply to a coalesced write ended.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Outcome {
    Ok,
    /// `TIMEOUT` / `TRANSPORT_ERROR`: re-send the latest value (up to `max_retries`).
    Retryable(String),
    /// `OUT_OF_RANGE`, `INVALID_PARAMS`, `FORBIDDEN`, ...: failed at once.
    Fatal(String),
    /// `NOT_CONNECTED` / engine gone: keep the value as waiting.
    NotConnected,
}

#[derive(Debug, Clone, PartialEq)]
pub enum Action<V> {
    /// Send `value` for `key`; call `on_reply(key, seq, ..)` with the result.
    Send { key: Key, seq: u64, value: V },
    /// Tell the UI the state of `key`.
    State {
        key: Key,
        state: WriteState,
        error: Option<String>,
    },
}

struct InFlight<V> {
    seq: u64,
    value: V,
    attempts: u8,
}

struct Slot<V> {
    in_flight: Option<InFlight<V>>,
    /// Value to send next and how many resends of it were made already.
    held: Option<(V, u8)>,
    last_send: Option<Instant>,
    waiting: Option<(V, Instant)>,
}

impl<V> Slot<V> {
    fn new() -> Self {
        Self {
            in_flight: None,
            held: None,
            last_send: None,
            waiting: None,
        }
    }

    fn is_pending(&self) -> bool {
        self.in_flight.is_some() || self.held.is_some() || self.waiting.is_some()
    }
}

pub struct Coalescer<V> {
    interval: Duration,
    max_retries: u8,
    expiry: Duration,
    next_seq: u64,
    /// Set by `on_lost`, cleared by `resume`: submits then join the waiting values.
    down: Option<Instant>,
    slots: HashMap<Key, Slot<V>>,
}

impl<V: Clone> Coalescer<V> {
    pub fn new(interval: Duration) -> Self {
        Self::with_policy(interval, 2, Duration::from_secs(60))
    }

    pub fn with_policy(interval: Duration, max_retries: u8, expiry: Duration) -> Self {
        Self {
            interval,
            max_retries,
            expiry,
            next_seq: 1,
            down: None,
            slots: HashMap::new(),
        }
    }

    fn state(key: &str, state: WriteState, error: Option<String>) -> Action<V> {
        Action::State {
            key: key.to_string(),
            state,
            error,
        }
    }

    /// Send the held value when nothing is in flight and the interval has elapsed (or `force`).
    fn try_send(&mut self, key: &str, now: Instant, force: bool, out: &mut Vec<Action<V>>) {
        let interval = self.interval;
        let Some(slot) = self.slots.get_mut(key) else {
            return;
        };
        if slot.in_flight.is_some() {
            return;
        }
        let due = force
            || slot
                .last_send
                .is_none_or(|t| now.saturating_duration_since(t) >= interval);
        if !due {
            return;
        }
        if let Some((value, attempts)) = slot.held.take() {
            let seq = self.next_seq;
            self.next_seq += 1;
            slot.last_send = Some(now);
            slot.in_flight = Some(InFlight {
                seq,
                value: value.clone(),
                attempts,
            });
            out.push(Action::Send {
                key: key.to_string(),
                seq,
                value,
            });
        }
    }

    /// Offer a new absolute value for `key`.
    pub fn submit(&mut self, key: Key, value: V, now: Instant) -> Vec<Action<V>> {
        let mut out = Vec::new();
        let down = self.down;
        let slot = self.slots.entry(key.clone()).or_insert_with(Slot::new);
        if let Some(lost_at) = down {
            // the link is down: edits join the waiting values (latest wins), expiry counts from
            // the loss
            let first = slot.waiting.is_none();
            slot.waiting = Some((value, lost_at));
            if first {
                out.push(Self::state(&key, WriteState::Waiting, None));
            }
            return out;
        }
        let was_pending = slot.is_pending();
        slot.held = Some((value, 0));
        if !was_pending {
            out.push(Self::state(&key, WriteState::Pending, None));
        }
        self.try_send(&key, now, false, &mut out);
        out
    }

    /// The reply for the send identified by (`key`, `seq`) arrived.
    pub fn on_reply(
        &mut self,
        key: &str,
        seq: u64,
        outcome: Outcome,
        now: Instant,
    ) -> Vec<Action<V>> {
        let mut out = Vec::new();
        let max_retries = self.max_retries;
        let Some(slot) = self.slots.get_mut(key) else {
            return out;
        };
        let Some(fl) = slot.in_flight.take_if(|f| f.seq == seq) else {
            return out; // stale (the link was lost meanwhile)
        };
        match outcome {
            Outcome::Ok => {
                if slot.held.is_none() {
                    if slot.waiting.is_none() {
                        out.push(Self::state(key, WriteState::Applied, None));
                    }
                } else {
                    self.try_send(key, now, false, &mut out);
                }
            }
            Outcome::Retryable(reason) => {
                if slot.held.is_some() {
                    // a newer value replaces the retry and starts with a fresh budget
                    self.try_send(key, now, false, &mut out);
                } else if fl.attempts < max_retries {
                    slot.held = Some((fl.value, fl.attempts + 1));
                    self.try_send(key, now, false, &mut out);
                } else {
                    out.push(Self::state(key, WriteState::Failed, Some(reason)));
                }
            }
            Outcome::Fatal(reason) => {
                if slot.held.is_some() {
                    // the newer value may be in range; the old one is failed silently
                    self.try_send(key, now, false, &mut out);
                } else {
                    out.push(Self::state(key, WriteState::Failed, Some(reason)));
                }
            }
            Outcome::NotConnected => {
                let value = slot.held.take().map_or(fl.value, |(v, _)| v);
                slot.waiting = Some((value, now));
                out.push(Self::state(key, WriteState::Waiting, None));
            }
        }
        out
    }

    /// Held values whose interval has elapsed (call from a timer), and expired waiting values.
    pub fn poll(&mut self, now: Instant) -> Vec<Action<V>> {
        let mut out = self.expire(now);
        let keys: Vec<Key> = self
            .slots
            .iter()
            .filter(|(_, s)| s.in_flight.is_none() && s.held.is_some())
            .map(|(k, _)| k.clone())
            .collect();
        for k in keys {
            self.try_send(&k, now, false, &mut out);
        }
        out
    }

    /// Send the held value of `key` now (pointer-up, Enter) unless one is in flight (it goes out
    /// on the reply).
    pub fn flush(&mut self, key: &str, now: Instant) -> Vec<Action<V>> {
        let mut out = Vec::new();
        self.try_send(key, now, true, &mut out);
        out
    }

    /// The link was lost: in-flight and held values become waiting.
    pub fn on_lost(&mut self, now: Instant) -> Vec<Action<V>> {
        self.down = Some(now);
        let mut out = Vec::new();
        for (key, slot) in &mut self.slots {
            let fl = slot.in_flight.take();
            let value = slot.held.take().map(|(v, _)| v).or(fl.map(|f| f.value));
            if let Some(v) = value {
                let first = slot.waiting.is_none();
                slot.waiting = Some((v, now));
                if first {
                    out.push(Self::state(key, WriteState::Waiting, None));
                }
            }
        }
        out
    }

    /// The link is back and the reads are done: send each waiting key once; expired ones drop.
    pub fn resume(&mut self, now: Instant) -> Vec<Action<V>> {
        self.down = None;
        let mut out = self.expire(now);
        let keys: Vec<Key> = self
            .slots
            .iter()
            .filter(|(_, s)| s.waiting.is_some())
            .map(|(k, _)| k.clone())
            .collect();
        for key in keys {
            let slot = self.slots.get_mut(&key).expect("key listed");
            let (value, _) = slot.waiting.take().expect("waiting listed");
            slot.held = Some((value, 0));
            out.push(Self::state(&key, WriteState::Pending, None));
            self.try_send(&key, now, true, &mut out);
        }
        out
    }

    /// Waiting values older than the expiry become `dropped`.
    pub fn expire(&mut self, now: Instant) -> Vec<Action<V>> {
        let expiry = self.expiry;
        let mut out = Vec::new();
        for (key, slot) in &mut self.slots {
            let old = slot
                .waiting
                .as_ref()
                .is_some_and(|(_, t)| now.saturating_duration_since(*t) >= expiry);
            if old {
                slot.waiting = None;
                out.push(Self::state(key, WriteState::Dropped, None));
            }
        }
        out
    }

    /// Forget everything (user disconnect): every pending or waiting key becomes `dropped`.
    pub fn drop_all(&mut self) -> Vec<Action<V>> {
        self.down = None;
        let mut out = Vec::new();
        for (key, slot) in &mut self.slots {
            if slot.is_pending() {
                out.push(Self::state(key, WriteState::Dropped, None));
            }
            *slot = Slot::new();
        }
        out
    }

    /// Keys pending (in flight or held) or waiting.
    pub fn pending_count(&self) -> usize {
        self.slots.values().filter(|s| s.is_pending()).count()
    }

    /// Earliest instant at which a held value becomes sendable.
    pub fn next_due(&self) -> Option<Instant> {
        self.slots
            .values()
            .filter(|s| s.in_flight.is_none() && s.held.is_some())
            .filter_map(|s| s.last_send.map(|t| t + self.interval))
            .min()
    }
}
