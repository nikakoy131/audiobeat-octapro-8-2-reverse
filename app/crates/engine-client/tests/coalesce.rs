//! `eq.set_band` coalescing: latest value wins per (ch, band), at most one send per 33 ms per
//! key (fake clock), the final value is flushed on release, keys are independent.

use engine_client::coalesce::Coalescer;
use std::time::{Duration, Instant};

const STEP: Duration = Duration::from_millis(33);

#[test]
fn first_value_is_sent_immediately() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    assert_eq!(c.submit((1, 12), 1.0, t0), Some(1.0));
}

#[test]
fn values_inside_the_window_are_held_and_the_latest_wins() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    assert_eq!(c.submit((1, 12), 1.0, t0), Some(1.0));
    assert_eq!(c.submit((1, 12), 2.0, t0 + Duration::from_millis(5)), None);
    assert_eq!(c.submit((1, 12), 3.0, t0 + Duration::from_millis(10)), None);
    assert!(c.poll(t0 + Duration::from_millis(20)).is_empty());
    assert_eq!(c.poll(t0 + Duration::from_millis(33)), vec![((1, 12), 3.0)]);
    assert!(c.poll(t0 + Duration::from_millis(40)).is_empty());
}

#[test]
fn at_most_one_send_per_window() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    let mut sent = 0;
    for ms in 0..330u64 {
        let now = t0 + Duration::from_millis(ms);
        if c.submit((1, 12), ms as f64, now).is_some() {
            sent += 1;
        }
        sent += c.poll(now).len();
    }
    assert!(sent <= 11, "sent {sent} in 330 ms");
    assert!(sent >= 9);
}

#[test]
fn flush_returns_the_pending_final_value_once() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    c.submit((1, 12), 1.0, t0);
    c.submit((1, 12), 2.0, t0 + Duration::from_millis(1));
    assert_eq!(c.flush((1, 12), t0 + Duration::from_millis(2)), Some(2.0));
    assert_eq!(c.flush((1, 12), t0 + Duration::from_millis(3)), None);
    assert!(c.poll(t0 + Duration::from_millis(100)).is_empty());
}

#[test]
fn keys_are_independent() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    assert_eq!(c.submit((1, 12), 1.0, t0), Some(1.0));
    assert_eq!(c.submit((1, 13), 5.0, t0), Some(5.0));
    assert_eq!(c.submit((2, 12), 7.0, t0), Some(7.0));
    assert_eq!(c.submit((1, 12), 2.0, t0 + Duration::from_millis(1)), None);
    assert_eq!(c.flush((1, 13), t0 + Duration::from_millis(1)), None);
    assert_eq!(c.flush((1, 12), t0 + Duration::from_millis(1)), Some(2.0));
}

#[test]
fn next_due_reports_the_earliest_pending_deadline() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    assert_eq!(c.next_due(), None);
    c.submit((1, 1), 1.0, t0);
    c.submit((1, 1), 2.0, t0 + Duration::from_millis(3));
    assert_eq!(c.next_due(), Some(t0 + STEP));
}
