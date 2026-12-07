"""The logic of N.4: a cancel or a terminate of jobs that have not started and of jobs with a task
running, for one job or for a batch, through the control API.

Every function takes the reads and the injections it makes as arguments, so the verdicts run
against fakes in the unit tests, and the test module wires them to the cluster.
"""

from collections import Counter
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass

from ...e2e.negatives import name_of
from .broker import Verdict, poll
from .crash import Sampler

# The statuses of `contracts/status`, which the lane's `TERMINAL` leaves `terminated` out of.
ENDED = ("succeeded", "partial", "failed", "cancelled", "terminated")
INVARIANTS = ("no_job_lost", "no_job_doubled", "caps_hold")
# The task that depends on the one the scenario stops.
DEPENDENT = "agg"
# A control request on a job the workflow already holds answers `requested`, and on a job that
# never started `applied`, which the control table of contracts/api/control.yaml fixes.
APPLIED = "applied"
REQUESTED = "requested"


@dataclass(frozen=True)
class Stop:
    """One catalogue entry: the action sent, and the status every job it reaches ends with."""

    action: str
    batch: bool

    @property
    def ended(self) -> str:
        return {"cancel": "cancelled", "terminate": "terminated"}[self.action]

    @property
    def asked(self) -> str:
        return f"job.{self.action}.requested"


STOPS = {
    "cancel_single": Stop("cancel", False),
    "cancel_batch": Stop("cancel", True),
    "terminate_single": Stop("terminate", False),
    "terminate_batch": Stop("terminate", True),
}


def names(events: Sequence) -> list[str]:
    return [name_of(row.type) for row in events]


def stop_jobs(
    run,
    stop: Stop,
    *,
    submit: Callable[[int], list[str]],
    running: Callable[[list[str]], list[str]],
    hold: Callable[[], AbstractContextManager],
    request: Callable[[list[str]], list[dict]],
    status: Callable[[str], str],
    events: Callable[[str], Sequence],
    workflows: Callable[[list[str]], Counter],
    stopped: Callable[[list[str]], dict[str, float]],
    quiet: Callable[[], bool],
    live: Callable[[], float],
    cap: Callable[[], float],
    jobs: int,
    wait_s: float,
    bound_s: float,
    ended_s: float,
    patience_s: float,
) -> Verdict:
    """Jobs with a task running, then jobs that admission has not started, and one control request
    for all of them, sent by this library once a task of a job is seen running.

    `submit(n)` accepts n jobs under the scenario's batch and returns their ids, `running(ids)`
    answers which of them have a task attempt that a worker started and has not ended, and `hold`
    keeps admission from starting any job while its block runs.

    The scenario passes when every job ended in the status of the action, each with the request
    recorded on its row before any end, a job that never started still without a workflow after
    admission is back and without a start event, no task that depends on a stopped one started,
    and the live jobs never passed the cap. The time from the request to the last worker ending
    its task is the recovery, which a bound only flags."""
    ours = submit(jobs)
    try:
        poll(lambda: running(ours), wait_s, "a task running")
    except TimeoutError as error:
        run.observe(str(error))
        return Verdict("not_reachable", dict.fromkeys(INVARIANTS, True), None)
    # Read while admission runs: its pod is the source of the metric, and none exists while held.
    ceiling = cap()
    with Sampler(live) as sampler:
        with hold():
            unstarted = submit(jobs)
            seen = running(ours)
            if not seen:
                run.observe("the task of every running job ended before the request")
                return Verdict("not_reachable", dict.fromkeys(INVARIANTS, True), None)
            run.observe(
                f"{len(seen)} of {len(ours)} jobs had a task attempt running and {len(unstarted)} "
                "were not started, when this library sent the request"
            )
            run.disrupt()
            answers = request(ours + unstarted)
            outcomes = sorted(a["outcome"] for a in answers if "outcome" in a)
            run.observe(f"the control API answered {outcomes}")
            row_first = {job: stop.asked in names(events(job)) for job in seen}
            applied = {job: status(job) == stop.ended for job in unstarted}
        try:
            poll(quiet, bound_s * 4, "the intake queue empty once admission is back")
            poll(
                lambda: all(status(j) in ENDED for j in ours + unstarted),
                ended_s,
                "every job ended",
            )
            stops = poll(
                lambda: _all(stopped(seen), seen), patience_s, "every running task stopped"
            )
        except TimeoutError as error:
            run.observe(str(error))
            return Verdict("fail", dict.fromkeys(INVARIANTS, True) | {"no_job_lost": False}, None)
    ids = ours + unstarted
    took = {job: at - run.disrupted_s for job, at in stops.items()}
    recovered = max(stops.values())
    for job, seconds in sorted(took.items()):
        run.observe(f"the task of {job} stopped {seconds:.1f} s after the request")
    run.observe(f"the promise bound is {bound_s:.1f} s")
    final = {job: status(job) for job in ids}
    found = workflows(ids)
    run.observe(f"final status: {sorted(Counter(final.values()).items())}")
    ordered = _row_first(stop, [events(job) for job in seen], row_first)
    run.observe(f"the request was on the row before the job ended: {ordered}")
    started = [job for job in unstarted if found[job] or "job.started" in names(events(job))]
    run.observe(
        f"{len(unstarted)} jobs not started before the request, {len(started)} started after it, "
        f"{sum(applied.values())} read {stop.ended} at once"
    )
    after = [job for job in ids if DEPENDENT in {row.task_id for row in events(job)}]
    run.observe(f"{len(after)} jobs have an event of the dependent task {DEPENDENT}")
    run.observe(f"live-job cap {ceiling:.0f}, largest live jobs sampled {sampler.peak:.0f}")
    invariants = {
        "no_job_lost": all(state == stop.ended for state in final.values()),
        "no_job_doubled": all(found[job] <= 1 for job in ids),
        "caps_hold": ceiling > 0 and sampler.peak <= ceiling,
    }
    correct = (
        ordered
        and not started
        and not after
        and all(applied.values())
        and all(found[job] == 1 for job in seen)
    )
    return Verdict(
        "pass" if correct and all(invariants.values()) else "fail", invariants, recovered
    )


def _all(found: dict[str, float], wanted: list[str]) -> dict[str, float] | None:
    return found if set(found) == set(wanted) else None


def _row_first(stop: Stop, histories: Sequence[Sequence], read_at_request: dict[str, bool]) -> bool:
    """Whether each running job's request event was already on its row when the request returned
    and stands before the event that ends the job."""
    ends = (f"job.{stop.ended}",)
    for history in histories:
        listed = names(history)
        if stop.asked not in listed:
            return False
        if any(end in listed and listed.index(end) < listed.index(stop.asked) for end in ends):
            return False
    return all(read_at_request.values())
