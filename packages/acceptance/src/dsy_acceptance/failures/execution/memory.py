"""The memory scenarios: a task larger than any pool, a worker pod that cannot start, and a task
that passes its container limit.

Each ends in one record under the run folder of `just failures`. A shape the platform refuses
before the scenario can reach it is recorded `not_reachable` with what was observed, never forced.
"""

import json
import time

import yaml
from dsy_faults.bounds import bound_s
from dsy_faults.cluster import Observation, State
from dsy_faults.docker import require_lock, require_started, run
from dsy_faults.errors import DeadlineExceeded, FaultsError

from ...clients import Failed
from ...e2e.negatives import of
from .surfaces import SIM, SIMULATE, SIMULATE_DEPLOYMENT, Job, Span, Surfaces, live
from .worker import (
    HOLD_S,
    POOLS,
    WAIT_FACTOR,
    Outcome,
    ended,
    entry_of,
    finish,
    running,
    schedule_to_start_s,
)

SLOT_ENV = "DSY_SLOT_MEMORY_MIB"
ALERT = "DsyScheduleToStartBreached"
AGG = "agg"
# The Pending scenario needs the compile of its job done before the simulate pool is missed.
PENDING_TASK_S = 2


def pools() -> dict:
    return yaml.safe_load(POOLS.read_text())["pools"]


def kubectl(surfaces: Surfaces, *args: str) -> str:
    require_lock()
    require_started(surfaces.cluster.cluster)
    done = run(["kubectl", f"--context={surfaces.cluster.context}", *args])
    if done.returncode != 0:
        raise FaultsError(f"kubectl {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def deployment(surfaces: Surfaces) -> dict:
    namespace, _, name = SIMULATE_DEPLOYMENT.partition("/")
    return json.loads(
        kubectl(surfaces, "get", "deployment", name, f"--namespace={namespace}", "-o", "json")
    )


def settled(surfaces: Surfaces, replicas: int) -> State:
    """The deployment's newest template is rolled out, `replicas` pods of it are ready and no pod
    of an older template is left."""

    def probe() -> Observation:
        found = deployment(surfaces)
        status = found.get("status", {})
        ready = status.get("readyReplicas", 0)
        current = (
            found["metadata"]["generation"] == status.get("observedGeneration")
            and status.get("updatedReplicas", 0) == replicas
            and status.get("replicas", 0) == replicas
            and ready == replicas
        )
        return Observation(current, f"{ready} of {replicas} ready, {status}")

    return State(f"the simulate deployment has {replicas} ready pods of its newest template", probe)


def container_env(surfaces: Surfaces) -> tuple[str, dict]:
    """The worker container's name and its slot memory entry as the deployment holds it."""
    container = deployment(surfaces)["spec"]["template"]["spec"]["containers"][0]
    entry = next(e for e in container["env"] if e["name"] == SLOT_ENV)
    return container["name"], entry


def set_env(surfaces: Surfaces, container: str, entry: dict) -> None:
    """Replaces the entry whole: a strategic merge keeps a null field's removal for the key the
    other form of the entry carries."""
    namespace, _, name = SIMULATE_DEPLOYMENT.partition("/")
    value = {"name": SLOT_ENV, "value": entry.get("value"), "valueFrom": entry.get("valueFrom")}
    patch = {"spec": {"template": {"spec": {"containers": [{"name": container, "env": [value]}]}}}}
    kubectl(
        surfaces, "patch", "deployment", name, f"--namespace={namespace}", "-p", json.dumps(patch)
    )


def restarts(surfaces: Surfaces, pod: str) -> int:
    found = json.loads(
        kubectl(surfaces, "get", "pods", "--all-namespaces", "-l", SIMULATE, "-o", "json")
    )
    item = next(i for i in found["items"] if i["metadata"]["name"] == pod)
    return sum(c["restartCount"] for c in item["status"].get("containerStatuses", []))


def memory_unschedulable() -> None:
    """Submits a job whose simulate task asks for more memory than the largest pool slot, and reads
    the verdict at placement and that no attempt started. The API refuses such a task at submit with
    INVALID_TEMPLATE, which is the pass; a job it admits is read for the typed verdict instead."""
    began = time.monotonic()
    entry = entry_of("memory_unschedulable")
    value_s, _ = bound_s(entry)
    out = Outcome()
    largest = max(p["memory_mib"] for p in pools().values())
    asked = largest + 1
    with live() as surfaces:
        out.see(f"largest pool slot {largest} MiB, the simulate task asks for {asked} MiB")
        try:
            job = surfaces.submit_task(
                {"workload": "fault", "args": {"mode": "slow_start", "seconds": 1}}, asked
            )
        except Failed as refusal:
            out.expect(
                "INVALID_TEMPLATE" in str(refusal),
                "the API refuses the task at submit with INVALID_TEMPLATE",
                f"the submit was refused: {refusal}",
            )
            out.held = {name: True for name in entry.invariants}
            finish(entry, out, began)
            return
        out.see(f"job {job.job_id} admitted")
        try:
            surfaces.cluster.wait_for(ended(surfaces, job), schedule_to_start_s() + value_s)
        except DeadlineExceeded as late:
            out.failed.append(f"the job did not end: {late}")
        status = surfaces.status(job)["status"]
        events = surfaces.events(job)
        failed = of(events, "task.failed", SIM)
        attempts = surfaces.attempts(job)
        out.expect(
            len(failed) == 1
            and str(failed[0].get("reason", "")).startswith("insufficient_memory:"),
            "one typed insufficient_memory verdict for the simulate task",
            f"task.failed events of {SIM}: {[f.get('reason') for f in failed]}",
        )
        out.expect(
            not attempts and not of(events, "task.attempt.failed", SIM),
            "no attempt of the simulate task started",
            f"simulate attempts in the history: {len(attempts)}",
        )
        out.held["no_job_lost"] = status == "failed" and bool(of(events, "job.failed"))
        out.held["no_job_doubled"] = (
            len(of(events, "job.failed")) == 1 and surfaces.executions(job) == 1
        )
        out.see(f"job {status}, {len(of(events, 'job.failed'))} job.failed event")
    finish(entry, out, began)


def memory_pending() -> None:
    """Scales the simulate pool to zero once the compile is done, so the simulate task waits with no
    worker. Reads the schedule-to-start timeout and the re-schedule with the doubled timeout, scales
    the pool back and reads the job's end, then reads the alert. The alert stays firing for the
    window its rule looks back over, so it is read after the recovery and its wait is not part of
    it."""
    began = time.monotonic()
    entry = entry_of("memory_pending")
    value_s, _ = bound_s(entry)
    out = Outcome()
    first_s = schedule_to_start_s()
    marks: dict[str, float] = {}
    with live() as surfaces:
        replicas = deployment(surfaces)["spec"]["replicas"]
        scaled = False
        try:
            surfaces.cluster.scale(SIMULATE_DEPLOYMENT, 0)
            scaled = True
            surfaces.cluster.wait_for(settled(surfaces, 0), WAIT_FACTOR * value_s)
            job = surfaces.submit_task(
                {"workload": "fault", "args": {"mode": "slow_start", "seconds": PENDING_TASK_S}}
            )

            def waiting() -> Observation:
                waits = surfaces.sim_waits(job)
                return Observation(
                    bool(waits) and not waits[0].started, f"simulate schedulings: {waits}"
                )

            seen = surfaces.cluster.wait_for(
                State("the simulate task is scheduled and no worker started it", waiting),
                first_s,
            )
            waited_from = time.monotonic()
            marks["first wait seen"] = time.time()
            out.see(f"{seen.detail}, pool at 0 replicas")

            def rescheduled() -> Observation:
                waits = surfaces.sim_waits(job)
                done = len(waits) > 1 and waits[0].ended == "TIMEOUT_TYPE_SCHEDULE_TO_START"
                return Observation(done, f"simulate schedulings: {waits}")

            seen = surfaces.cluster.wait_for(
                State("the first wait timed out and the task was scheduled again", rescheduled),
                WAIT_FACTOR * (first_s + value_s),
            )
            seen_s = time.monotonic() - waited_from
            out.see(f"{seen.detail}, {seen_s:.0f} s after the first wait was seen")
            waits = surfaces.sim_waits(job)
            # The scenario sees the scheduling and the timeout each up to a poll late, so two
            # sightings can be closer than the wait itself; Temporal's own times are the wait.
            # Temporal keeps a timer's due time to the millisecond, so a wait may read up to 1 ms
            # short of its timeout.
            first = next(s for s in surfaces.spans(job)[0] if s.task == SIM)
            waited_s = first.ended - first.scheduled
            out.expect(
                waits[0].schedule_to_start_s == first_s and waited_s >= first_s - 0.001,
                f"the first wait lasts the {first_s:.0f} s of the contract",
                f"first timeout {waits[0].schedule_to_start_s:.0f} s, timed out {waited_s:.1f} s "
                "after it was scheduled",
            )
            out.expect(
                waits[1].schedule_to_start_s == 2 * first_s,
                f"the re-schedule doubles the timeout to {2 * first_s:.0f} s",
                f"second timeout {waits[1].schedule_to_start_s:.0f} s",
            )
        finally:
            if scaled:
                marks["pool scale-up sent"] = time.time()
                surfaces.cluster.scale(SIMULATE_DEPLOYMENT, replicas)
        restored = time.monotonic()
        surfaces.cluster.wait_for(settled(surfaces, replicas), WAIT_FACTOR * value_s)
        marks["pool ready"] = time.time()
        try:
            surfaces.cluster.wait_for(ended(surfaces, job), WAIT_FACTOR * value_s)
        except DeadlineExceeded as late:
            out.failed.append(f"the job did not end after the pool was back: {late}")
        out.recovery_s = time.monotonic() - waited_from
        marks["job end seen"] = time.time()
        status = surfaces.status(job)["status"]
        events = surfaces.events(job)
        succeeded = of(events, "job.succeeded")
        out.held["no_job_lost"] = status == "succeeded"
        out.held["no_job_doubled"] = len(succeeded) == 1 and surfaces.executions(job) == 1
        out.see(
            f"pool back after {restored - waited_from:.0f} s of waiting; job {status}, "
            f"{len(succeeded)} job.succeeded event"
        )
        out.see(steps(*surfaces.spans(job), marks))
        fired = fired_alert(surfaces)
        out.see(
            f"{ALERT} {'fired' if fired else 'did not fire'}"
            + (f" at {fired}" if fired else f", Prometheus read: {surfaces.cluster.alert_cause}")
        )
    finish(entry, out, began)


def steps(spans: list[Span], closed: float | None, marks: dict[str, float]) -> str:
    """Each step of the recovery in seconds from the first scheduling of the simulate task, where
    the first wait starts: Temporal's times of the simulate and aggregate activities and of the
    workflow's close, and the scenario's own marks, in time order."""
    sims = [s for s in spans if s.task == SIM]
    if not sims:
        return "steps: the history holds no simulate scheduling"
    points = [
        ("first wait timed out", sims[0].ended),
        ("simulate scheduled again", sims[-1].scheduled if len(sims) > 1 else None),
        ("simulate started", sims[-1].started),
        ("simulate ended", sims[-1].ended),
        ("job closed", closed),
        *marks.items(),
    ]
    for agg in (s for s in spans if s.task == AGG):
        points += [
            ("aggregate scheduled", agg.scheduled),
            ("aggregate started", agg.started),
            ("aggregate ended", agg.ended),
        ]
    origin = sims[0].scheduled
    timed = sorted((at - origin, label) for label, at in points if at is not None)
    return "steps from the first simulate scheduling: " + ", ".join(
        f"{label} {at:.1f} s" for at, label in timed
    )


def fired_alert(surfaces: Surfaces) -> str | None:
    """When the schedule-to-start alert began to fire, or None if no read showed it firing."""
    try:
        surfaces.cluster.wait_for(
            State("the schedule-to-start alert is firing", lambda: alert_state(surfaces)), 120.0
        )
    except DeadlineExceeded:
        return None
    return next(a.active_since or "" for a in surfaces.cluster.alerts() if a.name == ALERT)


def alert_state(surfaces: Surfaces) -> Observation:
    names = [a.name for a in surfaces.cluster.alerts()]
    return Observation(ALERT in names, f"firing alerts {names}")


def memory_oom() -> None:
    """Doubles the guest's memory cap on the simulate worker, so a task holding the container's
    limit passes the cgroup limit below the cap, runs a memory_kill task, and reads that only the
    child died: each attempt ends oom_killed with no heartbeat timeout and the pod keeps its
    restarts. The downward API value is restored at the end."""
    began = time.monotonic()
    entry = entry_of("memory_oom")
    value_s, _ = bound_s(entry)
    out = Outcome()
    limit = int(pools()["simulate"]["memory_mib"])
    with live() as surfaces:
        replicas = deployment(surfaces)["spec"]["replicas"]
        container, original = container_env(surfaces)
        changed = False
        try:
            set_env(surfaces, container, {"value": str(2 * limit)})
            changed = True
            surfaces.cluster.wait_for(settled(surfaces, replicas), WAIT_FACTOR * value_s)
            out.see(f"{SLOT_ENV} set to {2 * limit} against a container limit of {limit} MiB")
            job = surfaces.submit_task(
                {"workload": "fault", "args": {"mode": "memory_kill", "mib": limit}}
            )
            surfaces.cluster.wait_for(running(surfaces, job), schedule_to_start_s())
            number, pod = surfaces.running_pod(job)
            restarts_before = restarts(surfaces, pod)
            uid = next(p.uid for p in surfaces.pods() if p.name == pod)
            out.see(f"attempt {number} on pod {pod} uid {uid}, {restarts_before} restarts")
            seen = time.monotonic()
            surfaces.cluster.wait_for(first_ended(surfaces, job), HOLD_S + WAIT_FACTOR * value_s)
            out.recovery_s = time.monotonic() - seen
            surfaces.cluster.wait_for(
                ended(surfaces, job), HOLD_S + WAIT_FACTOR * value_s + schedule_to_start_s()
            )
            attempts = surfaces.attempts(job)
            out.see("attempts: " + "; ".join(f"{a.identity} {a.ended}" for a in attempts))
            out.expect(
                bool(attempts) and all(a.ended == "failed:oom_killed" for a in attempts),
                "every attempt ends typed oom_killed at once, with no heartbeat_timeout",
                f"attempt ends {[a.ended for a in attempts]}",
            )
            out.expect(
                len(attempts) == 2,
                "two oom_killed attempts in a row end the task, one memory class per pool",
                f"{len(attempts)} attempts",
            )
            after = [p for p in surfaces.pods() if p.name == pod]
            restarts_after = restarts(surfaces, pod) if after else None
            out.expect(
                bool(after) and after[0].uid == uid and restarts_after == restarts_before,
                "the worker pod keeps its UID and restart count",
                f"pod {pod} present {bool(after)}, restarts {restarts_after}",
            )
            status = surfaces.status(job)["status"]
            events = surfaces.events(job)
            out.expect(
                status == "failed",
                "the job fails after the retries",
                f"job {status}, {len(of(events, 'job.failed'))} job.failed event",
            )
            out.held["no_job_lost"] = status == "failed" and bool(of(events, "job.failed"))
            out.held["no_job_doubled"] = (
                len(of(events, "job.failed")) == 1 and surfaces.executions(job) == 1
            )
        except DeadlineExceeded as late:
            out.failed.append(f"a wait passed its deadline: {late}")
            out.held = {name: False for name in entry.invariants}
        finally:
            if changed:
                set_env(surfaces, container, original)
                surfaces.cluster.wait_for(settled(surfaces, replicas), WAIT_FACTOR * value_s)
    finish(entry, out, began)


def first_ended(surfaces: Surfaces, job: Job) -> State:
    def probe() -> Observation:
        attempts = surfaces.attempts(job)
        done = bool(attempts) and attempts[0].ended != "open"
        return Observation(done, f"attempts {[a.ended for a in attempts]}")

    return State("the first attempt of the simulate task ended", probe)
