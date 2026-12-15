"""Device scheduler: one priority queue served by one worker (the amp is half-duplex).

Pure step function with an injected `now`, so engine tests run without threads or sleeping.
Priorities: P0 writes and operations (FIFO), P1 single reads requested by the UI, P2 bulk reads
(initial read, refresh), P3 heartbeat. Jobs are only ever created by callers, except the single
heartbeat job which `step()` adds itself when it is due, nothing of higher priority is waiting,
and no other transaction completed within the interval (specs/007-app-bluetooth FR-004/FR-008).
"""

import logging
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from octapro.engine import rpc

log = logging.getLogger("octapro.engine")

P0, P1, P2, P3 = 0, 1, 2, 3
Done = Callable[[Any, "Exception | None"], None]


@dataclass
class Job:
    fn: Callable[[], Any]
    done: Done
    priority: int
    req_id: int | None = None
    heartbeat: bool = field(default=False, repr=False)


class Scheduler:
    def __init__(self) -> None:
        self._cv = threading.Condition()
        self._queues: list[deque[Job]] = [deque() for _ in range(4)]
        self.in_flight: Job | None = None
        self._hb_fn: Callable[[], Any] | None = None
        self._hb_interval: Callable[[], float] = lambda: 3.0
        self._last_traffic = 0.0
        self._hb_queued = False

    # -- queue -------------------------------------------------------------------

    @property
    def depth(self) -> int:
        with self._cv:
            return sum(len(q) for q in self._queues)

    def submit(self, job: Job) -> None:
        with self._cv:
            self._queues[job.priority].append(job)
            self._cv.notify_all()

    def cancel(self, ids: list[int]) -> list[int]:
        """Remove queued jobs with these request ids; each is answered CANCELLED."""
        cancelled: list[Job] = []
        with self._cv:
            for q in self._queues:
                keep: deque[Job] = deque()
                for job in q:
                    if job.req_id is not None and job.req_id in ids:
                        cancelled.append(job)
                    else:
                        keep.append(job)
                q.clear()
                q.extend(keep)
        for job in cancelled:
            self._finish(job, None, rpc.RpcError(rpc.CANCELLED))
        return [j.req_id for j in cancelled if j.req_id is not None]

    def fail_all(self, make_error: Callable[[], Exception]) -> int:
        """Empty the queue, answering every job with a fresh error from `make_error`."""
        with self._cv:
            jobs = [j for q in self._queues for j in q]
            for q in self._queues:
                q.clear()
            self._hb_queued = False
        for job in jobs:
            self._finish(job, None, make_error())
        return len(jobs)

    # -- heartbeat ---------------------------------------------------------------

    def set_heartbeat(self, fn: Callable[[], Any], interval_s: Callable[[], float],
                      now: float) -> None:
        with self._cv:
            self._hb_fn = fn
            self._hb_interval = interval_s
            self._last_traffic = now
            self._cv.notify_all()

    def clear_heartbeat(self) -> None:
        with self._cv:
            self._hb_fn = None
            for q in self._queues:
                for job in [j for j in q if j.heartbeat]:
                    q.remove(job)
            self._hb_queued = False

    def note_traffic(self, now: float) -> None:
        with self._cv:
            self._last_traffic = now

    def _heartbeat_due(self, now: float) -> bool:
        return (
            self._hb_fn is not None
            and not self._hb_queued
            and not self._queues[P0]
            and now - self._last_traffic >= self._hb_interval()
        )

    def next_wakeup(self, now: float) -> float | None:
        """Seconds until `step` has something to do (0 = now); None = nothing scheduled."""
        with self._cv:
            if any(self._queues):
                return 0.0
            if self._hb_fn is None:
                return None
            return max(0.0, self._last_traffic + self._hb_interval() - now)

    def wait(self, timeout: float | None) -> None:
        """Block until a job is submitted or `timeout` elapses (worker thread idle wait)."""
        with self._cv:
            if not any(self._queues):
                self._cv.wait(timeout)

    # -- running ---------------------------------------------------------------------

    def _finish(self, job: Job, result: Any, exc: Exception | None) -> None:
        try:
            job.done(result, exc)
        except Exception:  # a broken reply must not kill the worker
            log.exception("job completion callback failed")

    def step(self, now: float) -> bool:
        """Run the next job (if any) to completion; True if something ran."""
        with self._cv:
            if self._heartbeat_due(now):
                fn = self._hb_fn
                assert fn is not None
                self._queues[P3].append(
                    Job(fn=fn, done=lambda _r, _e: None, priority=P3, heartbeat=True)
                )
                self._hb_queued = True
            job = next((q.popleft() for q in self._queues if q), None)
            if job is None:
                return False
            if job.heartbeat:
                self._hb_queued = False
                self._last_traffic = now
            self.in_flight = job
        try:
            result, exc = job.fn(), None
        except Exception as e:
            result, exc = None, e
        finally:
            with self._cv:
                self.in_flight = None
        self._finish(job, result, exc)
        return True
