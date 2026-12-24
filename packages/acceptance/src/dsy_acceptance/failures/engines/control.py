"""The logic of E.2: control requests sent while Temporal is down, and the dispatch API killed
during a call of 100,000 jobs, which the client then sends again.

Every function takes the reads and the injections it makes as arguments, so the verdicts run against
fakes in the unit tests, and `control_live` binds them to the cluster.
"""

import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..intake.broker import Verdict, poll
from ..intake.crash import Sampler
from ..intake.harness import Run

OUTAGE_INVARIANTS = ("no_job_lost", "no_job_doubled", "caps_hold")
KILL_INVARIANTS = ("no_job_lost", "no_job_doubled")
# The calls of the control routes on a job whose workflow the row holds answer `requested`, and on a
# job that never started `applied`, which the control table of contracts/api/control.yaml fixes.
REQUESTED = "requested"
# The statuses a job ends in for each action of the scenario.
ENDS = {"cancel": "cancelled", "pause": "paused"}


def names(events: Sequence) -> list[str]:
    """The event names of a job's rows, without the vendor prefix and the version suffix."""
    return [row.type.removeprefix("dev.dsy.").rsplit(".v", 1)[0] for row in events]


def control_in_outage(
    run: Run,
    *,
    submit: Callable[[int], list[str]],
    running: Callable[[list[str]], list[str]],
    take_down: Callable[[], None],
    unreachable: Callable[[], bool],
    bring_back: Callable[[], None],
    ready: Callable[[], bool],
    request: Callable[[str, list[str]], list[dict]],
    undelivered: Callable[[list[str]], int],
    accepted: Callable[[], int],
    status: Callable[[str], str],
    events: Callable[[str], Sequence],
    workflows: Callable[[list[str]], Counter],
    stopped: Callable[[list[str]], dict[str, float]],
    live: Callable[[], float],
    cap: Callable[[], float],
    jobs: int,
    wait_s: float,
    outage_s: float,
    bound_s: float,
    ended_s: float,
    restore_s: float,
) -> Verdict:
    """Jobs with a task running and jobs behind them, Temporal taken down, a cancel of the jobs with
    a task running and a pause of the others, and Temporal brought back.

    `submit(n)` accepts `n` jobs whose simulate task holds its worker, `running(ids)` answers which
    of them have a task attempt a worker started and has not ended, and `undelivered(ids)` counts
    the requests recorded on the rows and not yet delivered to the workflows.

    The scenario passes when both requests were accepted while Temporal was down and none was
    delivered until it was back, every job then ended in the status of its action, the accepted-job
    count is what it was, no job has a second workflow, no job gave its slot before its task
    stopped, and the live jobs never passed the cap. The time from the engine going down to the last
    job in its status is the recovery, which a bound only flags."""
    ids = submit(jobs)
    try:
        poll(lambda: running(ids), wait_s, "a task running")
    except TimeoutError as error:
        run.observe(str(error))
        return Verdict("not_reachable", dict.fromkeys(OUTAGE_INVARIANTS, True), None)
    cancels = running(ids)
    pauses = [job for job in ids if job not in cancels]
    ceiling, count_before, slots_before = cap(), accepted(), live()
    run.observe(
        f"{len(cancels)} jobs with a task running, to be cancelled, and {len(pauses)} behind "
        f"them, to be paused; {count_before} accepted jobs, {slots_before:g} live jobs"
    )
    with Sampler(live) as sampler:
        run.disrupt()
        take_down()
        try:
            poll(unreachable, restore_s, "Temporal unreachable")
        except TimeoutError as error:
            run.observe(str(error))
            return Verdict("not_reachable", dict.fromkeys(OUTAGE_INVARIANTS, True), None)
        went_down = time.monotonic()
        went_down_wall = time.time()
        answers = request("cancel", cancels) + (request("pause", pauses) if pauses else [])
        outcomes = Counter(a.get("outcome") for a in answers)
        recorded = undelivered(ids)
        slots_during = live()
        run.observe(f"while Temporal was down the control API answered {dict(outcomes)}")
        run.observe(
            f"{recorded} requests were recorded and not delivered, {slots_during:g} live jobs"
        )
        time.sleep(max(outage_s - (time.monotonic() - went_down), 0.0))
        bring_back()
        marks: list[tuple[str, float]] = []

        def since_down() -> float:
            return time.monotonic() - went_down

        def serving() -> bool:
            if ready():
                marks.append(("Temporal and both API ports ready", since_down()))
                return True
            return False

        deliveries: list[float] = []

        def delivered() -> bool:
            left = undelivered(ids)
            deliveries.extend([since_down()] * max(recorded - len(deliveries) - left, 0))
            return left == 0

        changed: list[float] = []

        def changed_to(job: str, action: str) -> str | None:
            state = _reached(status, job, ENDS[action])
            if state is not None:
                changed.append(since_down())
            return state

        try:
            poll(serving, restore_s, "Temporal and both API ports ready")
            poll(delivered, bound_s * 4, "every request delivered")
            final = {
                job: poll(
                    lambda j=job, a=action: changed_to(j, a),
                    ended_s,
                    f"job {job} {ENDS[action]}",
                )
                for action, group in (("cancel", cancels), ("pause", pauses))
                for job in group
            }
            stops = poll(lambda: _all(stopped(cancels), cancels), bound_s * 4, "every task stopped")
        except TimeoutError as error:
            run.observe(str(error))
            return Verdict(
                "fail", dict.fromkeys(OUTAGE_INVARIANTS, True) | {"no_job_lost": False}, None
            )
        recovered = time.time()
    # Every time is in seconds from the instant Temporal was seen unreachable, which is where the
    # recovery starts, so the scenario's own outage is the first part of it.
    run.observe(f"the scenario held Temporal down for {outage_s:g} s")
    for label, at in marks:
        run.observe(f"{label} {at:.1f} s after Temporal went down")
    run.observe(f"requests delivered: {_span(deliveries)} s after Temporal went down")
    run.observe(f"job status changes: {_span(changed)} s after Temporal went down")
    run.observe(
        f"tasks stopped: {_span([at - went_down_wall for at in stops.values()])} s after "
        "Temporal went down"
    )
    count_after = accepted()
    found = workflows(ids)
    run.observe(f"final status: {sorted(Counter(final.values()).items())}")
    run.observe(f"accepted jobs {count_before} before and {count_after} after")
    run.observe(f"workflows per job: {sorted(set(found[job] for job in ids))}")
    early = [job for job in cancels if _ended_before_stop(events(job), stops.get(job))]
    run.observe(f"{len(early)} of {len(cancels)} cancelled jobs ended before their task stopped")
    run.observe(f"live-job cap {ceiling:.0f}, largest live jobs sampled {sampler.peak:.0f}")
    invariants = {
        "no_job_lost": all(
            final[j] == ENDS[a] for a, g in (("cancel", cancels), ("pause", pauses)) for j in g
        )
        and count_after == count_before,
        "no_job_doubled": all(found[job] <= 1 for job in ids) and count_after == count_before,
        "caps_hold": ceiling > 0 and sampler.peak <= ceiling,
    }
    correct = (
        outcomes[REQUESTED] > 0
        and recorded >= outcomes[REQUESTED]
        and slots_during == slots_before
        and not early
        and all(found[job] == 1 for job in cancels)
    )
    return Verdict(
        "pass" if correct and all(invariants.values()) else "fail", invariants, recovered
    )


def _reached(status: Callable[[str], str], job: str, wanted: str) -> str | None:
    try:
        state = status(job)
    except OSError:
        # A restored cluster resets a connection now and then: the read is taken again.
        return None
    return state if state == wanted else None


def _span(times: Sequence[float]) -> str:
    """The first and the last of the times, which the steps of a recovery are compared by."""
    if not times:
        return "none"
    return f"{min(times):.1f} first, {max(times):.1f} last of {len(times)}"


def _all(found: dict[str, float], wanted: list[str]) -> dict[str, float] | None:
    return found if set(wanted) <= set(found) else None


def _ended_before_stop(history: Sequence, stopped_at: float | None) -> bool:
    """Whether the row of the job's end was written before its worker ended the task."""
    ends = [r for r in history if names([r])[0] == "job.cancelled"]
    return stopped_at is None or not ends or ends[0].event_time.timestamp() < stopped_at


@dataclass(frozen=True)
class Tally:
    """What the answer lines of the killed call and of the resend say about the entries."""

    covered: bool
    accepted_twice: list[int]
    accepted: int
    duplicate: int
    other: int


def tally(first: Sequence[dict], resend: Sequence[dict], entries: int) -> Tally:
    """The resend answers every index once, as `accepted` or `duplicate`, and no index was answered
    `accepted` by both calls."""
    answered = Counter(a["index"] for a in resend if a.get("index") is not None)
    outcomes = Counter(a.get("outcome") for a in resend)
    once = {a["index"] for a in first if a.get("outcome") == "accepted"}
    twice = sorted(
        a["index"] for a in resend if a.get("outcome") == "accepted" and a["index"] in once
    )
    covered = set(answered) == set(range(entries)) and set(answered.values()) == {1}
    outcomes = Counter(a.get("outcome") for a in resend if a.get("index") is not None)
    other = sum(n for outcome, n in outcomes.items() if outcome not in ("accepted", "duplicate"))
    return Tally(covered, twice, outcomes["accepted"], outcomes["duplicate"], other)


def api_killed(
    run: Run,
    *,
    send: Callable[[], object],
    rows: Callable[[], tuple[int, int]],
    published: Callable[[], int],
    kill: Callable[[], None],
    ready: Callable[[], bool],
    resend: Callable[[], Sequence[dict]],
    entries: int,
    part: int,
    wait_s: float,
    bound_s: float,
    patience_s: float,
) -> Verdict:
    """A call of `entries` jobs is sent, the dispatch API is killed once `part` rows are accepted,
    and once its replacement is ready the whole call is sent again.

    `send()` starts the call and returns it, with the `answers` it read and a `join` that waits for
    its end. `rows()` is the count of accepted rows of the call and of its distinct keys.

    The scenario passes when the resend answered every entry once, none of them `accepted` by both
    calls, the rows are exactly `entries` with no key twice, with no row lost. The time
    from the kill to the last row is the recovery, which a bound only flags."""
    began = time.monotonic()
    call = send()
    try:
        seen = poll(lambda: _partial(call, rows, part), wait_s, f"{part} accepted rows", 0.2)
    except TimeoutError as error:
        run.observe(str(error))
        return Verdict("not_reachable", dict.fromkeys(KILL_INVARIANTS, True), None)
    run.disrupt()
    killed = time.monotonic()
    kill()
    call.join(patience_s)
    run.observe(
        f"the dispatch API was killed {killed - began:.0f} s into the call with {seen} rows "
        f"accepted, and the call ended with {len(call.answers)} answers"
    )
    try:
        poll(ready, patience_s, "the replacement pod ready")
    except TimeoutError as error:
        run.observe(str(error))
        return Verdict("fail", dict.fromkeys(KILL_INVARIANTS, True) | {"no_job_lost": False}, None)
    sent_again = time.monotonic()
    answers = resend()
    resent_s = time.monotonic() - sent_again
    counted = tally(call.answers, answers, entries)
    run.observe(
        f"the resend took {resent_s:.0f} s and answered {counted.accepted} accepted and "
        f"{counted.duplicate} duplicate, {counted.other} otherwise"
    )
    recovered = time.time()
    total, keys = rows()
    # Admission is held, so the intake queues fill to their length limit and the publisher leaves
    # the other rows unpublished: the count is an observation, and the rows are the promise.
    run.observe(f"{total} accepted rows, {keys} distinct keys, {published()} published")
    run.observe(f"{len(counted.accepted_twice)} entries were accepted by both calls")
    run.observe(
        f"the promise bound is {bound_s:.1f} s, the call took {time.monotonic() - began:.0f} s"
    )
    invariants = {
        "no_job_lost": total == entries and counted.covered,
        "no_job_doubled": keys == total and not counted.accepted_twice,
    }
    correct = counted.covered and counted.other == 0
    return Verdict(
        "pass" if correct and all(invariants.values()) else "fail", invariants, recovered
    )


def _partial(call, rows: Callable[[], tuple[int, int]], part: int) -> int | None:
    """The rows accepted so far once there are `part` of them, and None while there are fewer. A
    call that ended first has nothing left to kill."""
    total = rows()[0]
    if total >= part and call.is_running():
        return total
    if not call.is_running():
        raise TimeoutError(f"the call ended with {total} of the {part} rows before a kill")
    return None
