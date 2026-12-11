//! Coalescing of rapid writes: latest value wins per key, at most one send per `interval`
//! per key, the final value is flushed on demand. Pure logic with an explicit clock.

use std::collections::HashMap;
use std::time::{Duration, Instant};

/// Write key, e.g. `eq:1:12`, `gain:2`, `master`, `delay:3`, `hpf:1`, `lpf:1`.
pub type Key = String;

struct Slot<V> {
    last_sent: Option<Instant>,
    pending: Option<V>,
}

pub struct Coalescer<V> {
    interval: Duration,
    slots: HashMap<Key, Slot<V>>,
}

impl<V> Coalescer<V> {
    pub fn new(interval: Duration) -> Self {
        Self {
            interval,
            slots: HashMap::new(),
        }
    }

    /// Offer a value. Returns it when it may be sent now, otherwise holds it (replacing any
    /// older held value of the same key).
    pub fn submit(&mut self, key: Key, value: V, now: Instant) -> Option<V> {
        let interval = self.interval;
        let slot = self.slots.entry(key).or_insert(Slot {
            last_sent: None,
            pending: None,
        });
        let due = slot
            .last_sent
            .is_none_or(|t| now.saturating_duration_since(t) >= interval);
        if due {
            slot.last_sent = Some(now);
            slot.pending = None;
            Some(value)
        } else {
            slot.pending = Some(value);
            None
        }
    }

    /// Held values whose window has elapsed (call from a timer).
    pub fn poll(&mut self, now: Instant) -> Vec<(Key, V)> {
        let interval = self.interval;
        let mut out = Vec::new();
        for (key, slot) in &mut self.slots {
            let due = slot
                .last_sent
                .is_none_or(|t| now.saturating_duration_since(t) >= interval);
            if due {
                if let Some(v) = slot.pending.take() {
                    slot.last_sent = Some(now);
                    out.push((key.clone(), v));
                }
            }
        }
        out
    }

    /// Take the held value of `key` for an immediate final send.
    pub fn flush(&mut self, key: Key, now: Instant) -> Option<V> {
        let slot = self.slots.get_mut(&key)?;
        let v = slot.pending.take();
        if v.is_some() {
            slot.last_sent = Some(now);
        }
        v
    }

    /// Forget every held value (disconnect: pending writes are never replayed).
    pub fn drop_pending(&mut self) {
        for slot in self.slots.values_mut() {
            slot.pending = None;
        }
    }

    /// Earliest instant at which a held value becomes sendable.
    pub fn next_due(&self) -> Option<Instant> {
        self.slots
            .values()
            .filter(|s| s.pending.is_some())
            .filter_map(|s| s.last_sent.map(|t| t + self.interval))
            .min()
    }
}
