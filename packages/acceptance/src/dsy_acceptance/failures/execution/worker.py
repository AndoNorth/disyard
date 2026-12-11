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
from subprocess import CompletedProcess

import yaml
from dsy_faults.bounds import REPO_ROOT, bound_s
from dsy_faults.cluster import Observation, Pod, State
from dsy_faults.docker import require_lock, run
from dsy_faults.errors import DeadlineExceeded, FaultsError
from dsy_faults.record import build, write
from dsy_faults.runner import catalogue, run_dir
from dsy_faults.scenario import Entry
from dsy_keys import attempt_identity

from .surfaces import (
    SIM,
    SIMULATE,
    SIMULATE_DEPLOYMENT,
    TEMPORAL_PORT,
    Attempt,
    Job,
    Surfaces,
    live,
)

# How long the simulate task holds before it writes its result: long enough to inject mid-attempt
# and short enough that the replacement attempt finishes within a minute of starting.
HOLD_S = 45
POOLS = REPO_ROOT / "contracts/temporal/pools.yaml"
# The deadlines are this many times the bound, so a slow recovery is recorded as over and not as a
# timeout of the wait.
WAIT_FACTOR = 3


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


# How long the simulate task holds before it writes its result: long enough to cut the pod from
# Temporal once the attempt runs, and well short of the pool's heartbeat timeout, so Temporal does
# not time the attempt out before its output exists.
LOST_HOLD_S = 20
# The exit status of `in_pod_network` when the node has no ready sandbox of the pod.
NO_SANDBOX = 3


def in_pod_network(pod: Pod, command: str) -> CompletedProcess:
    """Runs `command` in the network namespace of the pod's sandbox, entered from its node's
    container, so it touches no other pod."""
    require_lock()
    script = (
        f"id=$(crictl pods -q --namespace {pod.namespace} --name '^{pod.name}$' --state ready)"
        f' && {{ [ -n "$id" ] || exit {NO_SANDBOX}; }}'
        " && pid=$(crictl inspectp -o go-template --template '{{.info.pid}}' \"$id\")"
        f' && nsenter -t "$pid" -n {command}'
    )
    return run(["docker", "exec", pod.node or "", "sh", "-c", script])


# Every packet the pod sends to the Temporal frontend, the long-lived connection its heartbeats and
# its completion use included, and none to the object store.
TEMPORAL_DROP = f"OUTPUT -p tcp --dport {TEMPORAL_PORT} -j DROP"


def cut_from_temporal(pod: Pod) -> str:
    """Drops what the pod sends to Temporal, so the attempt still writes its output and its
    completion never reaches the server. The rule lives in the pod's own namespace and goes with
    the pod."""
    done = in_pod_network(pod, f"iptables -I {TEMPORAL_DROP}")
    if done.returncode != 0:
        raise FaultsError(f"could not cut pod {pod.name} from Temporal: {done.stderr.strip()}")
    return f"pod {pod.name} cut from Temporal: packets to port {TEMPORAL_PORT} dropped"


def reconnect(pod: Pod) -> str:
    """Removes the drop rule from the pod, or reads that the pod's sandbox, and the rule with it,
    is gone."""
    done = in_pod_network(pod, f"iptables -D {TEMPORAL_DROP}")
    if done.returncode == NO_SANDBOX:
        return f"cleanup: pod {pod.name} has no sandbox left on {pod.node}, nor the drop rule"
    if done.returncode != 0:
        raise FaultsError(f"could not remove the drop rule of {pod.name}: {done.stderr.strip()}")
    return f"cleanup: the drop rule removed from pod {pod.name}"


def lost_completion() -> None:
    """Cuts the attempt's pod from Temporal once the attempt runs, waits for the attempt's output
    object, checks that no completion is recorded, and force deletes the pod. The window between
    the output and the completion is then held open by the cut instead of lasting the fraction of
    a second the worker takes to report, and it needs no hook in the worker."""
    began = time.monotonic()
    entry = entry_of("lost_completion")
    value_s, _ = bound_s(entry)
    out = Outcome()
    with live() as surfaces:
        job = surfaces.submit(LOST_HOLD_S)
        surfaces.cluster.wait_for(running(surfaces, job), schedule_to_start_s())
        number, name = surfaces.running_pod(job)
        first = attempt_identity(number, 0)
        pod = old_pod(surfaces, name)
        deleted = False
        try:
            out.see(f"attempt {first} running on pod {pod.name} uid {pod.uid} on {pod.node}")
            out.see(cut_from_temporal(pod))
            early = [k for k in surfaces.objects_of(job) if k.split("/")[-2] == first]
            out.expect(
                not early,
                "the pod is cut from Temporal before the attempt writes its output",
                f"output objects of {first} when cut: {len(early)}",
            )

            def appeared() -> Observation:
                made = [k for k in surfaces.objects_of(job) if k.split("/")[-2] == first]
                if made:
                    return Observation(True, f"output object {made[0]}")
                return Observation(False, f"no output object of {first} yet")

            seen = surfaces.cluster.wait_for(
                State(entry.trigger.state, appeared), LOST_HOLD_S + schedule_to_start_s()
            )
            completed = [a.identity for a in surfaces.attempts(job) if a.ended == "completed"]
            out.expect(
                not completed,
                "the output object exists and no completion is recorded",
                f"{seen.detail}, completions recorded: {completed or 'none'}",
            )
            if not completed:
                injected = time.monotonic()
                surfaces.cluster.delete_pod(SIMULATE, 0)
                deleted = True
                out.see(f"pod {pod.name} force deleted")
        finally:
            if not deleted:
                out.see(reconnect(pod))
        if not deleted:
            settle(surfaces, entry, job, out)
            finish(entry, out, began)
            return
        try:
            again = surfaces.cluster.wait_for(running(surfaces, job, number), WAIT_FACTOR * value_s)
            out.recovery_s = time.monotonic() - injected
            out.see(f"replacement: {again.detail} after {out.recovery_s:.1f} s")
        except DeadlineExceeded as late:
            out.failed.append(f"no replacement attempt: {late}")
        out.see(reconnect(pod))
        settle(surfaces, entry, job, out)
        old = next((a for a in surfaces.attempts(job) if a.number == number), None)
        out.expect(
            old is not None and old.ended == "timed_out:TIMEOUT_TYPE_HEARTBEAT",
            "a second attempt starts after the heartbeat timeout",
            f"first attempt {first} ended {old.ended if old else 'absent'}",
        )
        kept = [k for k in surfaces.objects_of(job) if k.split("/")[-2] == first]
        out.expect(
            bool(kept),
            "the output object of the first attempt stays present",
            f"output of {first} still present: {len(kept)} objects",
        )
    finish(entry, out, began)
