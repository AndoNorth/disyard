"""Carries a schedule out in time: each call goes at its planned offset, or as soon after as its
tenant has a free slot, and is never dropped. The runner measures when a call is released and leaves
sending it, and writing its `request` line, to `send`.

A set `stop` ends a run early: the runner releases no further call and returns once every call it
released has returned, so each of them is answered in the ledger.
"""

import threading
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from itertools import groupby

from .arrival import HoldDepthController, PlannedCall
from .ledger import LedgerWriter
from .models import ObservationLine
from .ports import Clock

MICROS = 1_000_000
STOP_STEP_S = 0.25

# Sends one call and returns when its answer is read. `planned_at` and `sent_at` are integer
# microseconds from the start of the run, and `sent_at` is never below `planned_at`.
Send = Callable[[PlannedCall, int, int], None]


class SystemClock:
    def now(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


class _Failures:
    """The first error of the sending threads, raised by the caller once they have ended."""

    def __init__(self) -> None:
        self.first: Exception | None = None
        self.stopped = threading.Event()

    def record(self, error: Exception) -> None:
        if self.first is None:
            self.first = error
        self.stopped.set()

    def raise_first(self) -> None:
        if self.first is not None:
            raise self.first


def _since(clock: Clock, start: float) -> int:
    return round((clock.now() - start) * MICROS)


class Stop:
    """Asks a run to end early. Setting and reading it take no lock, so a signal handler may set it
    at any moment: a `threading.Event` would deadlock when the handler interrupts its thread inside
    the event's `wait` or `set`, since both hold the lock that `set` takes. Nothing waits on it, and
    `sleep_until_stopped` reads it between short sleeps."""

    def __init__(self) -> None:
        self._set = False

    def set(self) -> None:
        self._set = True

    def is_set(self) -> bool:
        return self._set


def sleep_until_stopped(clock: Clock, seconds: float, stop: Stop | None) -> None:
    """Sleeps `seconds` on the clock, in steps of at most STOP_STEP_S that end the sleep once `stop`
    is set, or in one step when there is no `stop`."""
    if stop is None:
        clock.sleep(seconds)
        return
    end = clock.now() + seconds
    while not stop.is_set() and (left := end - clock.now()) > 0:
        clock.sleep(min(left, STOP_STEP_S))


def run_open_loop(
    calls: Sequence[PlannedCall],
    send: Send,
    *,
    calls_in_flight: int,
    clock: Clock | None = None,
    stop: Stop | None = None,
) -> None:
    """Sends every call at its offset from now. A tenant has at most `calls_in_flight` calls open,
    and a call that finds them all open waits for one to end, so its lag shows in `sent_at`."""
    clock = clock or SystemClock()
    stop = stop or Stop()
    start = clock.now()
    failures = _Failures()
    workers: list[threading.Thread] = []

    def one(call: PlannedCall, sent_at: int, slots: threading.Semaphore) -> None:
        try:
            send(call, call.offset_us, sent_at)
        except Exception as error:
            failures.record(error)
        finally:
            slots.release()

    def tenant(own: list[PlannedCall]) -> None:
        slots = threading.Semaphore(calls_in_flight)
        for call in own:
            if wait := start + call.offset_us / MICROS - clock.now():
                sleep_until_stopped(clock, max(wait, 0), stop)
            slots.acquire()
            if failures.stopped.is_set() or stop.is_set():
                return
            sent_at = max(_since(clock, start), call.offset_us)
            sender = threading.Thread(target=one, args=(call, sent_at, slots), daemon=True)
            workers.append(sender)
            sender.start()

    by_tenant = [list(own) for _, own in groupby(sorted(calls, key=_tenant_of), key=_tenant_of)]
    loops = [threading.Thread(target=tenant, args=(own,), daemon=True) for own in by_tenant]
    for loop in loops:
        loop.start()
    for loop in loops:
        loop.join()
    for sender in workers:
        sender.join()
    failures.raise_first()


def _tenant_of(call: PlannedCall) -> str:
    return call.tenant


def run_hold_depth(
    controller: HoldDepthController,
    send: Send,
    *,
    ledger: LedgerWriter,
    run_id: str,
    allow_backlog: bool = False,
    clock: Clock | None = None,
    stop: Stop | None = None,
) -> None:
    """Polls the controller every `poll_s` and sends the calls it launches, until every job is
    sent and answered. The depth of each tenant at the start is written as an `observation` line,
    and Backlog is raised before anything is sent when a tenant has one and `allow_backlog` is
    not set."""
    clock = clock or SystemClock()
    stop = stop or Stop()
    for tenant, depth in controller.start(allow_backlog).items():
        ledger.append(
            ObservationLine(
                kind="observation",
                ts=datetime.now(UTC),
                run_id=run_id,
                name="depth",
                tenant=tenant,
                value=depth,
            )
        )
    start = clock.now()
    failures = _Failures()
    workers: list[threading.Thread] = []

    def one(call: PlannedCall, at: int) -> None:
        try:
            send(call, at, at)
        except Exception as error:
            failures.record(error)
        finally:
            controller.finished(call)

    while not controller.done and not failures.stopped.is_set() and not stop.is_set():
        for call in controller.poll():
            sender = threading.Thread(target=one, args=(call, _since(clock, start)), daemon=True)
            workers.append(sender)
            sender.start()
        sleep_until_stopped(clock, controller.policy.poll_s, stop)
    for sender in workers:
        sender.join()
    failures.raise_first()
