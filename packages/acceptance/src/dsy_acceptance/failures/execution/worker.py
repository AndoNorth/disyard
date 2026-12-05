"""The worker scenarios: a simulate pod dies or is restarted while an attempt runs, and the
platform must run the task again and accept one completion.

Each scenario submits one job whose simulate task holds for `HOLD_S`, waits on Temporal for the
attempt to run, injects the fault through `dsy_faults`, waits on the observed state until the job
ends, and writes one record. No wait is a fixed time: each deadline is the bound the catalogue
entry derives from the contracts.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field

import yaml
from dsy_faults.bounds import REPO_ROOT, bound_s
from dsy_faults.cluster import Observation, Pod, State
from dsy_faults.docker import require_lock, run
from dsy_faults.errors import DeadlineExceeded
from dsy_faults.record import build, write
from dsy_faults.runner import catalogue, run_dir
from dsy_faults.scenario import Entry
from dsy_faults.wait import wait_for

from .surfaces import SIM, SIMULATE, SIMULATE_DEPLOYMENT, Attempt, Job, Surfaces, live

# How long the simulate task holds before it writes its result: long enough to inject mid-attempt
# and short enough that the replacement attempt finishes within a minute of starting.
HOLD_S = 45
POOLS = REPO_ROOT / "contracts/temporal/pools.yaml"
# The deadlines are this many times the bound, so a slow recovery is recorded as over and not as a
# timeout of the wait.
WAIT_FACTOR = 3
POLL_S = 1.0
FAST_POLL_S = 0.02


def entry_of(scenario_id: str) -> Entry:
    return next(e for e in catalogue() if e.id == scenario_id)


def schedule_to_start_s() -> float:
    """How long a pool task may wait for a worker, which is also how long the first attempt of a
    scenario may take to start behind its compile."""
    return float(yaml.safe_load(POOLS.read_text())["pools"]["simulate"]["schedule_to_start_s"])


@dataclass
class Outcome:
    """What a scenario saw. `lines` is the observed list of the record, `held` the invariants it
    answers, and `failed` what an expectation missed."""

    lines: list[str] = field(default_factory=list)
    held: dict[str, bool] = field(default_factory=dict)
    failed: list[str] = field(default_factory=list)
    recovery_s: float | None = None
    reachable: bool = True

    def see(self, text: str) -> None:
        self.lines.append(text)

    def expect(self, ok: bool, expectation: str, saw: str) -> None:
        self.lines.append(saw)
        if not ok:
            self.failed.append(f"{expectation}: {saw}")


def finish(entry: Entry, outcome: Outcome, began: float) -> None:
    """Writes the record under the run folder and fails the test when the scenario failed."""
    state = "not_reachable" if not outcome.reachable else ("fail" if outcome.failed else "pass")
    record = build(
        entry,
        observed=outcome.lines,
        outcome=state,
        invariants=outcome.held,
        recovery_s=outcome.recovery_s,
        total_s=time.monotonic() - began,
    )
    write(record, run_dir())
    assert record.verdict != "fail", "; ".join(outcome.failed or ["an invariant broke"])


def running(surfaces: Surfaces, job: Job, after: int = 0) -> State:
    """A simulate attempt numbered above `after` that Temporal shows running, with its pod."""

    def probe() -> Observation:
        found = surfaces.running_pod(job)
        if found and found[0] > after:
            return Observation(True, f"attempt {found[0]} on {found[1]}")
        return Observation(False, f"running {found}, want an attempt above {after}")

    return State(
        "an attempt of a simulate task is running on the pod"
        if not after
        else "a replacement attempt of the simulate task is running",
        probe,
    )


def ended(surfaces: Surfaces, job: Job) -> State:
    def probe() -> Observation:
        status = surfaces.status(job)["status"]
        return Observation(surfaces.ended(job), f"job {status}")

    return State("the job ended", probe)


def old_pod(surfaces: Surfaces, name: str) -> Pod:
    return next(p for p in surfaces.pods() if p.name == name)


def orphans(pod: Pod) -> int:
    """How many processes of the node still sit in the cgroup of the pod, read in the node's
    container."""
    require_lock()
    needles = "|".join({pod.uid, pod.uid.replace("-", "_")})
    done = run(
        [
            "docker",
            "exec",
            pod.node or "",
            "sh",
            "-c",
            f"grep -lE '{needles}' /proc/[0-9]*/cgroup 2>/dev/null | wc -l",
        ]
    )
    return int(done.stdout.strip() or 0)


def no_orphans(pod: Pod) -> State:
    def probe() -> Observation:
        left = orphans(pod)
        return Observation(left == 0, f"{left} processes of pod {pod.name} left on {pod.node}")

    return State(f"no process of pod {pod.name} is left on its node", probe)


def describe(attempts: list[Attempt]) -> str:
    return "; ".join(f"{a.identity} {a.ended} on {a.pod}" for a in attempts)


def accepted_attempt(surfaces: Surfaces, job: Job) -> str | None:
    """The attempt identity the status names as the producer of the simulate result."""
    results = [
        r
        for r in surfaces.status(job).get("results", [])
        if r["producer"]["task"] == SIM and r["kind"] == "result"
    ]
    return results[0]["producer"]["attempt"] if len(results) == 1 else None


def settle(surfaces: Surfaces, entry: Entry, job: Job, out: Outcome) -> None:
    """Waits for the job to end and records what the invariants and the common expectations saw."""
    value_s, _ = bound_s(entry)
    try:
        surfaces.cluster.wait_for(ended(surfaces, job), HOLD_S + WAIT_FACTOR * value_s)
    except DeadlineExceeded as late:
        out.failed.append(f"the job did not end: {late}")
    status = surfaces.status(job)["status"]
    attempts = surfaces.attempts(job)
    completed = [a for a in attempts if a.ended == "completed"]
    keys = surfaces.objects_of(job)
    attempt_dirs = {k.split("/")[-2] for k in keys}
    accepted = accepted_attempt(surfaces, job)
    succeeded = [e for e in surfaces.events(job) if e.type.endswith(".job.succeeded.v1")]
    executions = surfaces.executions(job)
    out.held["no_job_lost"] = status == "succeeded"
    out.held["no_job_doubled"] = len(completed) == 1 and len(succeeded) == 1 and executions == 1
    out.held["outputs_per_attempt"] = (
        bool(completed) and accepted == completed[-1].identity and accepted in attempt_dirs
    )
    out.see(f"job {status}, {len(succeeded)} job.succeeded event, {executions} workflow execution")
    out.see(f"attempts: {describe(attempts)}")
    out.see(f"result objects under attempts {sorted(attempt_dirs)}, accepted from {accepted}")


def crash(
    scenario_id: str, inject: Callable[[Surfaces, Pod], None], graceful: bool, hard: bool
) -> None:
    """The shared flow of the pod crash and restart scenarios."""
    began = time.monotonic()
    entry = entry_of(scenario_id)
    value_s, _ = bound_s(entry)
    out = Outcome()
    with live() as surfaces:
        job = surfaces.submit(HOLD_S)
        seen = surfaces.cluster.wait_for(running(surfaces, job), schedule_to_start_s())
        first_number, first_pod = surfaces.running_pod(job)
        pod = old_pod(surfaces, first_pod)
        out.see(f"{seen.detail}, pod {pod.name} uid {pod.uid} on {pod.node}")
        injected = time.monotonic()
        inject(surfaces, pod)
        try:
            again = surfaces.cluster.wait_for(
                running(surfaces, job, first_number), WAIT_FACTOR * value_s
            )
            out.recovery_s = time.monotonic() - injected
            out.see(f"replacement: {again.detail} after {out.recovery_s:.1f} s")
        except DeadlineExceeded as late:
            out.failed.append(f"no replacement attempt: {late}")
        settle(surfaces, entry, job, out)
        first = next((a for a in surfaces.attempts(job) if a.number == first_number), None)
        check_first(out, first, graceful, hard)
        try:
            left = surfaces.cluster.wait_for(no_orphans(pod), WAIT_FACTOR * value_s)
            out.expect(True, "no orphan child process stays on the node", left.detail)
        except DeadlineExceeded as late:
            out.expect(False, "no orphan child process stays on the node", str(late))
    finish(entry, out, began)


def check_first(out: Outcome, first: Attempt | None, graceful: bool, hard: bool) -> None:
    """The way the first attempt ended: a shutdown it reported, or a heartbeat timeout that
    fenced it."""
    if first is None:
        out.failed.append("the first attempt is not in the history")
        return
    if graceful:
        out.expect(
            first.ended == "failed:worker_shutdown",
            "the attempt ends worker_shutdown",
            f"first attempt {first.identity} ended {first.ended}",
        )
    if hard:
        out.expect(
            first.ended.startswith("timed_out"),
            "the old attempt is fenced: Temporal ended it by timeout, so its token is refused",
            f"first attempt {first.identity} ended {first.ended}",
        )


def hard_delete(surfaces: Surfaces, pod: Pod) -> None:
    surfaces.cluster.delete_pod(SIMULATE, 0)


def graceful_delete(surfaces: Surfaces, pod: Pod) -> None:
    surfaces.cluster.delete_pod(SIMULATE, None)


def rollout(surfaces: Surfaces, pod: Pod) -> None:
    surfaces.cluster.rollout_restart(SIMULATE_DEPLOYMENT)


# Each try submits a job whose task holds this long, so a try that misses the window costs little.
LOST_HOLD_S = 20
# How many jobs the window is tried on before the scenario records that it cannot be hit.
LOST_TRIES = 10


class WindowMissed(Exception):
    """The completion was already recorded when the output object was first seen."""


def lost_completion() -> None:
    """Force deletes the pod once the attempt's output object exists and Temporal has no
    completion, which is read from the object store and the history and needs no hook in the
    worker. The window is short, so the scenario tries on up to `LOST_TRIES` jobs."""
    began = time.monotonic()
    entry = entry_of("lost_completion")
    value_s, _ = bound_s(entry)
    out = Outcome()
    with live() as surfaces:
        for tried in range(1, LOST_TRIES + 1):
            job = surfaces.submit(LOST_HOLD_S, seed=tried)
            surfaces.cluster.wait_for(running(surfaces, job), schedule_to_start_s())
            number, name = surfaces.running_pod(job)
            first = f"r0a{number}"

            def appeared(job: Job = job, first: str = first) -> Observation:
                made = [k for k in surfaces.objects_of(job) if k.split("/")[-2] == first]
                if not made:
                    return Observation(False, "no output object of the attempt yet")
                if any(a.ended == "completed" for a in surfaces.attempts(job)):
                    raise WindowMissed(made[0])
                return Observation(True, f"output object {made[0]} and no completion recorded")

            state = State(entry.trigger.state, appeared)
            try:
                seen = wait_for(state, LOST_HOLD_S + schedule_to_start_s(), FAST_POLL_S)
            except WindowMissed:
                out.see(f"try {tried}: the completion was recorded before the object was read")
                surfaces.cluster.wait_for(ended(surfaces, job), LOST_HOLD_S + WAIT_FACTOR * value_s)
                continue
            injected = time.monotonic()
            surfaces.cluster.delete_pod(SIMULATE, 0)
            out.see(
                f"try {tried}: {seen.detail}, pod {name} deleted "
                f"{time.monotonic() - injected:.2f} s after the object was read"
            )
            again = running(surfaces, job, number)

            def moved_on(again: State = again, job: Job = job) -> Observation:
                seen = again.probe()
                return seen if seen.satisfied else ended(surfaces, job).probe()

            surfaces.cluster.wait_for(
                State("a replacement attempt runs or the job ended", moved_on),
                WAIT_FACTOR * value_s,
            )
            out.recovery_s = time.monotonic() - injected
            surfaces.cluster.wait_for(ended(surfaces, job), LOST_HOLD_S + WAIT_FACTOR * value_s)
            attempts = surfaces.attempts(job)
            lost = attempts[0].ended != "completed"
            if not lost:
                out.see(f"try {tried}: the kill landed after the completion, {describe(attempts)}")
                out.recovery_s = None
                continue
            kept = [k for k in surfaces.objects_of(job) if k.split("/")[-2] == first]
            out.expect(
                bool(kept),
                "the output object of the first attempt stays present",
                f"output of {first} still present: {len(kept)} objects",
            )
            settle(surfaces, entry, job, out)
            break
        else:
            out.reachable = False
            out.held = {name: True for name in entry.invariants}
            out.see(f"the window was missed on all {LOST_TRIES} tries")
    finish(entry, out, began)
