"""The deliberate pause of the soak's 60 h job: a seeded fault, which `fault` builds into the
job's bundle, pauses it after a checkpoint, the slot is released, and a patched resume continues it
from that checkpoint. It uses the long job itself, so it adds no job and takes no second slot.

The record it returns is the `pause` evidence that C14 reads.
"""

import random
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from dsy_faults.cluster import Cluster

from dsy_characterize.soak.timetable import (
    HOUR_S,
    LONG_JOB_END_S,
    LONG_JOB_START_S,
    Timetable,
)

CLASS = "long"
PAUSED = "paused"
RUNNING = "running"
# The pause starts at least this long into the long job, so a checkpoint exists to resume from.
AFTER_START_S = 6 * HOUR_S
# It also ends this long before the job's planned end, so the resumed job still finishes in the run.
BEFORE_END_S = 6 * HOUR_S
HOLD_S = 30 * 60
# Time kept after the hold for the resume to land before the next disruption may start.
RESUME_MARGIN_S = 15 * 60
POLL_S = 5.0


class PauseError(Exception):
    """The pause or the resume did not reach the state it waits for."""


@dataclass(frozen=True)
class JobView:
    state: str
    slots_held: int


class Jobs(Protocol):
    def view(self, job_id: str) -> JobView: ...

    def resume_patched(self, job_id: str) -> str:
        """Sends the patched template; returns the outcome the control API gave."""
        ...

    def admitted_ahead(self, job_class: str, since_s: float, until_s: float) -> list[str]:
        """The jobs of the class, other than the paused one, admitted in the span although they
        were submitted after it."""
        ...


@dataclass(frozen=True)
class PausePlan:
    # The seeded fault fires at this second of the run.
    at_s: int
    hold_s: int


def plan(seed: int, timetable: Timetable, hold_s: int = HOLD_S) -> PausePlan:
    """The start of the pause, inside the span of the long job, with its hold and the resume
    margin clear of every disruption and of the max-load window; the same for a seed and a
    timetable."""
    rng = random.Random(seed)
    span = hold_s + RESUME_MARGIN_S
    low = LONG_JOB_START_S + AFTER_START_S
    high = min(LONG_JOB_END_S, timetable.length_s) - BEFORE_END_S
    busy = [(e.at_s, e.ends_at_s) for e in timetable.entries]
    if timetable.max_load_window is not None:
        busy.append(timetable.max_load_window)
    starts = [(g0, g1 - span) for g0, g1 in _gaps(busy, low, high) if g1 - g0 >= span]
    if not starts:
        raise PauseError("no time in the long job's span is clear of the disruptions")
    first, last = starts[rng.randrange(len(starts))]
    return PausePlan(rng.randint(first, last), hold_s)


def _gaps(busy: Sequence[tuple[int, int]], low: int, high: int) -> list[tuple[int, int]]:
    """The spans of [low, high] that no busy interval touches."""
    gaps, cursor = [], low
    for start, end in sorted(busy):
        if start > cursor:
            gaps.append((cursor, min(start, high)))
        cursor = max(cursor, end)
        if cursor >= high:
            return gaps
    gaps.append((cursor, high))
    return gaps


def run_pause(
    pause: PausePlan,
    job_id: str,
    jobs: Jobs,
    cluster: Cluster,
    timeout_s: float,
    start: float | None = None,
    now: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> dict:
    """Waits for the planned time, waits for the seeded fault to pause the job and release its
    slot, holds the pause, resumes the job with the patched template and waits until it runs.

    Times are seconds from `start`. Raises PauseError when the job does not pause, or does not run
    again, within `timeout_s` of the step that waits.
    """
    began = now() if start is None else start

    def at() -> float:
        return now() - began

    def wait(until: Callable[[JobView], bool], what: str) -> JobView:
        deadline = at() + timeout_s
        while True:
            view = jobs.view(job_id)
            if until(view):
                return view
            if at() >= deadline:
                raise PauseError(f"{job_id} did not {what} within {timeout_s:g} s: {view}")
            sleep(POLL_S)

    sleep(max(0.0, pause.at_s - at()))
    cluster.annotate(f"pause {job_id}: wait for the seeded fault")
    wait(lambda v: v.state == PAUSED, "pause")
    paused_at = at()
    wait(lambda v: v.state == PAUSED and v.slots_held == 0, "release its slot")
    released = at()
    cluster.annotate(f"pause {job_id}: paused, slot released")

    sleep(max(0.0, paused_at + pause.hold_s - at()))
    requested = at()
    cluster.annotate(f"pause {job_id}: resume with the patched bundle")
    outcome = jobs.resume_patched(job_id)
    if outcome != "resumed":
        raise PauseError(f"the resume of {job_id} answered {outcome}")
    wait(lambda v: v.state == RUNNING and v.slots_held > 0, "run again")
    resumed = at()
    cluster.annotate(f"pause {job_id}: resumed")
    return {
        "job_id": job_id,
        "class": CLASS,
        "paused_at_s": round(paused_at),
        "slot_released_at_s": round(released),
        "resume_requested_at_s": round(requested),
        "resumed_at_s": round(resumed),
        "admitted_ahead": jobs.admitted_ahead(CLASS, requested, resumed),
    }
