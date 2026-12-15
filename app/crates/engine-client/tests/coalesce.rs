//! In-flight-aware keyed coalescing (feature 007): one in flight per key, newest held value goes
//! out on the reply (not sooner than 33 ms after the last send), retries, loss, resume, expiry.

use engine_client::coalesce::{Action, Coalescer, Outcome, WriteState};
use std::time::{Duration, Instant};

const STEP: Duration = Duration::from_millis(33);

type A = Action<f64>;

fn ms(t0: Instant, n: u64) -> Instant {
    t0 + Duration::from_millis(n)
}

fn sends(a: &[A]) -> Vec<(String, u64, f64)> {
    a.iter()
        .filter_map(|x| match x {
            Action::Send { key, seq, value } => Some((key.clone(), *seq, *value)),
            _ => None,
        })
        .collect()
}

fn states(a: &[A]) -> Vec<(String, WriteState)> {
    a.iter()
        .filter_map(|x| match x {
            Action::State { key, state, .. } => Some((key.clone(), *state)),
            _ => None,
        })
        .collect()
}

fn k(s: &str) -> String {
    s.to_string()
}

#[test]
fn first_value_is_sent_at_once_and_marks_pending() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    let a = c.submit(k("gain:2"), 1.0, t0);
    assert_eq!(sends(&a), vec![(k("gain:2"), 1, 1.0)]);
    assert_eq!(states(&a), vec![(k("gain:2"), WriteState::Pending)]);
    assert_eq!(c.pending_count(), 1);
}

#[test]
fn one_in_flight_per_key_and_the_latest_held_value_goes_out_on_the_reply() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    c.submit(k("gain:2"), 1.0, t0);
    for i in 2..=40u64 {
        let a = c.submit(k("gain:2"), i as f64, ms(t0, i));
        assert!(sends(&a).is_empty(), "no second send while in flight");
    }
    assert_eq!(c.pending_count(), 1);
    // reply 2 s later: the held 40 goes out at once
    let a = c.on_reply("gain:2", 1, Outcome::Ok, ms(t0, 2000));
    assert_eq!(sends(&a), vec![(k("gain:2"), 2, 40.0)]);
    assert!(states(&a).is_empty(), "still pending, no applied yet");
    let a = c.on_reply("gain:2", 2, Outcome::Ok, ms(t0, 4000));
    assert_eq!(states(&a), vec![(k("gain:2"), WriteState::Applied)]);
    assert_eq!(c.pending_count(), 0);
}

#[test]
fn held_value_waits_for_the_33_ms_spacing_after_a_fast_reply() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    c.submit(k("master"), 1.0, t0);
    c.submit(k("master"), 2.0, ms(t0, 2));
    // reply after 5 ms: too soon to send
    let a = c.on_reply("master", 1, Outcome::Ok, ms(t0, 5));
    assert!(sends(&a).is_empty());
    assert!(c.poll(ms(t0, 20)).is_empty());
    assert_eq!(c.next_due(), Some(t0 + STEP));
    let a = c.poll(ms(t0, 33));
    assert_eq!(sends(&a), vec![(k("master"), 2, 2.0)]);
}

#[test]
fn keys_are_independent() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    assert_eq!(sends(&c.submit(k("gain:1"), 1.0, t0)).len(), 1);
    assert_eq!(sends(&c.submit(k("gain:2"), 2.0, t0)).len(), 1);
    assert_eq!(sends(&c.submit(k("eq:1:12"), 3.0, t0)).len(), 1);
    assert_eq!(c.pending_count(), 3);
}

#[test]
fn retryable_failure_resends_twice_then_fails() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    c.submit(k("gain:2"), 7.0, t0);
    let r = || Outcome::Retryable("TIMEOUT".into());
    let a = c.on_reply("gain:2", 1, r(), ms(t0, 100));
    assert_eq!(sends(&a), vec![(k("gain:2"), 2, 7.0)]);
    let a = c.on_reply("gain:2", 2, r(), ms(t0, 200));
    assert_eq!(sends(&a), vec![(k("gain:2"), 3, 7.0)]);
    let a = c.on_reply("gain:2", 3, r(), ms(t0, 300));
    assert!(sends(&a).is_empty());
    match &a[0] {
        Action::State { state, error, .. } => {
            assert_eq!(*state, WriteState::Failed);
            assert_eq!(error.as_deref(), Some("TIMEOUT"));
        }
        other => panic!("{other:?}"),
    }
    assert_eq!(c.pending_count(), 0);
}

#[test]
fn a_newer_value_replaces_a_retry() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    c.submit(k("gain:2"), 7.0, t0);
    c.submit(k("gain:2"), 8.0, ms(t0, 10));
    let a = c.on_reply(
        "gain:2",
        1,
        Outcome::Retryable("TIMEOUT".into()),
        ms(t0, 100),
    );
    assert_eq!(sends(&a), vec![(k("gain:2"), 2, 8.0)]);
}

#[test]
fn non_retryable_failure_is_failed_at_once() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    c.submit(k("gain:2"), 99.0, t0);
    let a = c.on_reply(
        "gain:2",
        1,
        Outcome::Fatal("OUT_OF_RANGE".into()),
        ms(t0, 10),
    );
    assert!(sends(&a).is_empty());
    assert_eq!(states(&a), vec![(k("gain:2"), WriteState::Failed)]);
    assert_eq!(c.pending_count(), 0);
}

#[test]
fn loss_moves_in_flight_and_held_to_waiting_and_resume_sends_each_once() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    c.submit(k("gain:2"), 1.0, t0);
    c.submit(k("gain:2"), 2.0, ms(t0, 5)); // held
    c.submit(k("master"), 5.0, t0); // in flight only
    let a = c.on_lost(ms(t0, 50));
    let mut st = states(&a);
    st.sort_by(|a, b| a.0.cmp(&b.0));
    assert_eq!(
        st,
        vec![
            (k("gain:2"), WriteState::Waiting),
            (k("master"), WriteState::Waiting)
        ]
    );
    assert_eq!(c.pending_count(), 2);
    // the stale reply of the old send is ignored
    assert!(c.on_reply("master", 3, Outcome::Ok, ms(t0, 60)).is_empty());
    // an edit while down joins the waiting value (latest wins)
    c.submit(k("gain:2"), 3.0, ms(t0, 1000));
    assert_eq!(c.pending_count(), 2);
    let a = c.resume(ms(t0, 5000));
    let mut s = sends(&a);
    s.sort_by(|a, b| a.0.cmp(&b.0));
    assert_eq!(s.len(), 2);
    assert_eq!((s[0].0.as_str(), s[0].2), ("gain:2", 3.0));
    assert_eq!((s[1].0.as_str(), s[1].2), ("master", 5.0));
    // a second resume sends nothing
    assert!(sends(&c.resume(ms(t0, 5001))).is_empty());
}

#[test]
fn not_connected_reply_keeps_the_value_waiting() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    c.submit(k("gain:2"), 1.0, t0);
    let a = c.on_reply("gain:2", 1, Outcome::NotConnected, ms(t0, 10));
    assert_eq!(states(&a), vec![(k("gain:2"), WriteState::Waiting)]);
    assert_eq!(c.pending_count(), 1);
    let a = c.resume(ms(t0, 1000));
    assert_eq!(sends(&a), vec![(k("gain:2"), 2, 1.0)]);
}

#[test]
fn waiting_values_expire_after_60_s_counted_from_the_loss() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    c.submit(k("gain:2"), 1.0, t0);
    c.on_lost(ms(t0, 100));
    assert!(c.expire(ms(t0, 59_000)).is_empty());
    let a = c.expire(ms(t0, 60_100));
    assert_eq!(states(&a), vec![(k("gain:2"), WriteState::Dropped)]);
    assert_eq!(c.pending_count(), 0);
    // resume after expiry sends nothing
    assert!(sends(&c.resume(ms(t0, 61_000))).is_empty());
}

#[test]
fn resume_drops_what_expired_and_sends_the_rest() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    c.submit(k("gain:2"), 1.0, t0);
    c.on_lost(ms(t0, 10));
    let a = c.resume(ms(t0, 70_000));
    assert_eq!(states(&a), vec![(k("gain:2"), WriteState::Dropped)]);
    assert!(sends(&a).is_empty());
}

#[test]
fn drop_all_forgets_everything() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    c.submit(k("gain:2"), 1.0, t0);
    c.submit(k("gain:2"), 2.0, ms(t0, 1));
    c.submit(k("master"), 1.0, t0);
    c.on_lost(ms(t0, 5));
    let a = c.drop_all();
    assert_eq!(states(&a).len(), 2);
    assert!(states(&a).iter().all(|(_, s)| *s == WriteState::Dropped));
    assert_eq!(c.pending_count(), 0);
    assert!(c.resume(ms(t0, 100)).is_empty());
    // after a drop, submits are normal again
    assert_eq!(sends(&c.submit(k("gain:2"), 9.0, ms(t0, 200))).len(), 1);
}

#[test]
fn flush_sends_a_held_value_unless_one_is_in_flight() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    c.submit(k("gain:2"), 1.0, t0);
    c.submit(k("gain:2"), 2.0, ms(t0, 1));
    assert!(sends(&c.flush("gain:2", ms(t0, 2))).is_empty()); // in flight
    c.on_reply("gain:2", 1, Outcome::Ok, ms(t0, 3)); // too soon, stays held
    assert_eq!(
        sends(&c.flush("gain:2", ms(t0, 4))),
        vec![(k("gain:2"), 2, 2.0)]
    );
}

#[test]
fn at_most_one_send_per_interval_without_replies_in_between() {
    let t0 = Instant::now();
    let mut c = Coalescer::new(STEP);
    let mut sent = 0;
    for n in 0..330u64 {
        let now = ms(t0, n);
        sent += sends(&c.submit(k("eq:1:12"), n as f64, now)).len();
        sent += sends(&c.poll(now)).len();
        // instant replies
        if let Some(seq) = (sent > 0).then_some(sent as u64) {
            sent += sends(&c.on_reply("eq:1:12", seq, Outcome::Ok, now)).len();
        }
    }
    assert!(sent <= 11, "sent {sent} in 330 ms");
    assert!(sent >= 9, "sent {sent} in 330 ms");
}
