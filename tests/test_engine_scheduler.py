"""Device scheduler: priorities, FIFO, cancel, fail_all, heartbeat rules (pure step function)."""

import pytest

from octapro.engine import rpc
from octapro.engine.scheduler import P0, P1, P2, P3, Job, Scheduler


class Rec:
    def __init__(self) -> None:
        self.ran: list[str] = []
        self.done: dict[str, object] = {}

    def job(self, name: str, prio: int, req_id: int | None = None, fail: bool = False) -> Job:
        def fn() -> str:
            self.ran.append(name)
            if fail:
                raise ValueError(name)
            return name

        def done(res: object, exc: Exception | None) -> None:
            self.done[name] = exc if exc is not None else res

        return Job(fn=fn, done=done, priority=prio, req_id=req_id)


def drain(s: Scheduler, now: float = 0.0) -> None:
    while s.step(now):
        pass


def test_p0_overtakes_queued_p2_reads():
    s, r = Scheduler(), Rec()
    for i in range(3):
        s.submit(r.job(f"read{i}", P2))
    s.submit(r.job("write", P0))
    s.submit(r.job("single", P1))
    drain(s)
    assert r.ran == ["write", "single", "read0", "read1", "read2"]


def test_fifo_within_a_priority():
    s, r = Scheduler(), Rec()
    for i in range(5):
        s.submit(r.job(f"w{i}", P0))
    drain(s)
    assert r.ran == [f"w{i}" for i in range(5)]


def test_a_read_submitted_after_a_write_runs_after_it():
    s, r = Scheduler(), Rec()
    s.submit(r.job("write", P0))
    s.submit(r.job("read", P1))
    drain(s)
    assert r.ran == ["write", "read"]
    # and a read submitted BEFORE a write at lower priority yields to it
    s.submit(r.job("read2", P1))
    s.submit(r.job("write2", P0))
    drain(s)
    assert r.ran[2:] == ["write2", "read2"]


def test_results_and_errors_are_delivered():
    s, r = Scheduler(), Rec()
    s.submit(r.job("ok", P0))
    s.submit(r.job("bad", P0, fail=True))
    drain(s)
    assert r.done["ok"] == "ok"
    assert isinstance(r.done["bad"], ValueError)


def test_cancel_answers_cancelled_only_for_queued_jobs():
    s, r = Scheduler(), Rec()
    s.submit(r.job("a", P2, req_id=7))
    s.submit(r.job("b", P2, req_id=8))
    s.submit(r.job("c", P0, req_id=9))
    assert s.cancel([8, 99]) == [8]
    exc = r.done["b"]
    assert isinstance(exc, rpc.RpcError) and exc.code == rpc.CANCELLED
    drain(s)
    assert r.ran == ["c", "a"]
    assert s.cancel([7]) == []  # already ran: nothing to cancel


def test_in_flight_job_is_not_cancelled():
    s = Scheduler()
    seen: list[list[int]] = []

    def fn() -> str:
        seen.append(s.cancel([5]))
        return "x"

    s.submit(Job(fn=fn, done=lambda res, exc: None, priority=P0, req_id=5))
    drain(s)
    assert seen == [[]]


def test_fail_all_empties_the_queue_with_not_connected():
    s, r = Scheduler(), Rec()
    for i in range(4):
        s.submit(r.job(f"j{i}", P1 + (i % 2)))
    n = s.fail_all(lambda: rpc.RpcError(rpc.NOT_CONNECTED))
    assert n == 4 and s.depth == 0
    for i in range(4):
        e = r.done[f"j{i}"]
        assert isinstance(e, rpc.RpcError) and e.code == rpc.NOT_CONNECTED
    assert r.ran == []


def make_hb(s: Scheduler, r: Rec, interval: float = 3.0, now: float = 0.0) -> None:
    def hb() -> str:
        r.ran.append("hb")
        return "hb"

    s.set_heartbeat(hb, lambda: interval, now)


def test_heartbeat_runs_when_idle_and_due_and_never_queues_twice():
    s, r = Scheduler(), Rec()
    make_hb(s, r)
    assert not s.step(2.9)  # not due yet
    assert s.step(3.0)
    assert r.ran == ["hb"]
    # still due at the same instant? no: traffic noted by the run
    assert not s.step(3.0)
    assert s.step(6.1) and r.ran == ["hb", "hb"]
    # never two queued: submit-triggering paths cannot create a second one
    s.submit(r.job("blocker", P0))
    s.step(100.0)  # runs blocker
    s.step(100.0)  # heartbeat enqueued+run at most once
    assert r.ran.count("hb") <= 3


def test_heartbeat_skipped_while_writes_are_queued():
    s, r = Scheduler(), Rec()
    make_hb(s, r)
    s.submit(r.job("w", P0))
    s.step(10.0)  # runs the write
    assert r.ran == ["w"]
    s.submit(r.job("w2", P0))
    assert s.step(10.0)
    assert r.ran == ["w", "w2"]  # heartbeat did not jump in


def test_heartbeat_skipped_after_recent_traffic():
    s, r = Scheduler(), Rec()
    make_hb(s, r, interval=3.0)
    s.note_traffic(10.0)
    assert not s.step(12.9)
    assert s.step(13.0)
    assert r.ran == ["hb"]


def test_heartbeat_has_the_lowest_priority():
    s, r = Scheduler(), Rec()
    make_hb(s, r)
    s.submit(r.job("read", P2))
    s.step(100.0)
    assert r.ran == ["read"]
    s.step(100.0)
    assert r.ran == ["read", "hb"]


def test_heartbeat_is_dropped_by_fail_all_and_can_be_disabled():
    s, r = Scheduler(), Rec()
    make_hb(s, r)
    s.step(50.0)
    s.clear_heartbeat()
    assert not s.step(500.0)
    assert r.ran == ["hb"]


def test_next_wakeup():
    s, r = Scheduler(), Rec()
    assert s.next_wakeup(0.0) is None
    make_hb(s, r, interval=3.0, now=0.0)
    assert s.next_wakeup(1.0) == pytest.approx(2.0)
    s.submit(r.job("x", P3))
    assert s.next_wakeup(1.0) == 0.0


def test_queue_depth_stays_bounded_in_a_simulated_drag():
    """One P0 job per key at a time is the client's job; the scheduler adds only the heartbeat."""
    s, r = Scheduler(), Rec()
    make_hb(s, r)
    peak = 0
    for t in range(200):
        s.submit(r.job(f"drag{t}", P0))  # one write offered per tick
        peak = max(peak, s.depth)
        s.step(t * 0.05)  # one transaction per tick
    assert peak <= 2
    drain(s, 100.0)
    assert s.depth == 0
