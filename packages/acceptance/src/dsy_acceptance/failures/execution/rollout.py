"""The rollout scenarios: a new build of the workflow worker is made current while jobs are open,
and the pool worker deployments are restarted while tasks run.

Each ends in one record under the run folder of `just failures`. What a scenario changes in the
cluster it puts back, and says so in a line of `observed` that starts `cleanup:`.
"""

import contextlib
import json
import time

from dsy_clusterkit import CONTROL, WORKERS
from dsy_faults.bounds import REPO_ROOT, bound_s
from dsy_faults.cluster import Observation, State
from dsy_faults.errors import DeadlineExceeded
from dsy_faults.scenario import Entry
from dsy_workflow import versioning
from dsy_workflow.harness import POOL_WORKERS
from dsy_workflow.harness.cluster import Cluster as Harness
from temporalio.service import RPCError

from ...clients import temporal
from .memory import kubectl
from .surfaces import Job, Surfaces, live
from .worker import (
    HOLD_S,
    WAIT_FACTOR,
    Outcome,
    describe,
    ended,
    entry_of,
    finish,
    running,
    schedule_to_start_s,
    settle,
)

# The deployments are listed in these namespaces, where every long-running service of the platform
# keeps its single replica.
NAMESPACES = (CONTROL, WORKERS)
# A job opened before the rollout must still be open when the new build becomes current, and a
# deploy takes minutes, so these jobs are submitted only once the new build is deployed.
OPEN_JOBS = 2


def deployments(surfaces: Surfaces) -> list[dict]:
    found = []
    for namespace in NAMESPACES:
        listed = json.loads(
            kubectl(surfaces, "get", "deployments", f"--namespace={namespace}", "-o", "json")
        )
        found.extend(listed["items"])
    return found


def one_ready_each(surfaces: Surfaces) -> State:
    """Every deployment of the platform has one replica of its newest template, ready, and no pod
    of an older template is left."""

    def probe() -> Observation:
        pending = []
        for item in deployments(surfaces):
            status = item.get("status", {})
            name = item["metadata"]["name"]
            ready = (
                item["metadata"]["generation"] == status.get("observedGeneration")
                and status.get("replicas", 0) == 1
                and status.get("updatedReplicas", 0) == 1
                and status.get("readyReplicas", 0) == 1
            )
            if not ready:
                pending.append(
                    f"{name} {status.get('readyReplicas', 0)} ready of {status.get('replicas', 0)}"
                )
        return Observation(not pending, "; ".join(pending) or "every deployment has one ready pod")

    return State("every deployment has one ready pod of its newest template", probe)


def build_of(surfaces: Surfaces, job: Job) -> str:
    """The build the job is pinned to, read from the describe of its workflow."""
    try:
        described = surfaces.loop.run_until_complete(
            temporal.describe(surfaces.workflows, job.job_id)
        )
    except RPCError:
        # Admission has not started the workflow yet.
        return ""
    info = described.raw_description.workflow_execution_info.versioning_info
    return info.deployment_version.build_id


def pinned_to(surfaces: Surfaces, job: Job, build: str) -> State:
    def probe() -> Observation:
        found = build_of(surfaces, job)
        return Observation(found == build, f"job {job.job_id} runs on build {found or 'none yet'}")

    return State(f"the job runs on build {build}", probe)


def open_with_one_running(surfaces: Surfaces, jobs: list[Job]) -> State:
    """The first job's simulate task is running and no job has ended. The simulate pool has one
    slot, so the others wait behind it, still open."""
    first = running(surfaces, jobs[0])

    def probe() -> Observation:
        seen = first.probe()
        done = [job.job_id for job in jobs if surfaces.ended(job)]
        return Observation(seen.satisfied and not done, f"{seen.detail}; ended: {done or 'none'}")

    return State("the jobs are open and one simulate task is running", probe)


def new_build_id() -> str:
    """A build id that is a valid label value and deployment name suffix, and differs per run."""
    return f"x4-{int(time.time())}"


def put_back(surfaces: Surfaces, harness: Harness, old: str, new: str, out: Outcome) -> None:
    """Makes the old build current again and deletes the new build's deployment once no open job is
    pinned to it, then waits for one ready pod of each deployment."""
    client = surfaces.workflows
    loop = surfaces.loop

    def drained() -> Observation:
        count = loop.run_until_complete(versioning.drainage(client, new))
        return Observation(count.drained, f"{count.pinned} open jobs pinned to build {new}")

    loop.run_until_complete(versioning.set_current(client, old))
    surfaces.cluster.wait_for(State(f"no open job is pinned to build {new}", drained), 120.0)
    loop.run_until_complete(versioning.retire(client, new, harness.deleter()))
    seen = surfaces.cluster.wait_for(one_ready_each(surfaces), 300.0)
    out.see(f"cleanup: build {old} is current again and build {new} is deleted, {seen.detail}")


def declared(entry: Entry, out: Outcome) -> None:
    """Keeps the invariants the entry declares: `settle` also answers outputs_per_attempt, which
    these entries leave to the scenarios that exercise attempts."""
    out.held = {name: ok for name, ok in out.held.items() if name in entry.invariants}


def rollout_workflow_worker() -> None:
    """Deploys a new build of the workflow worker beside the current one, opens jobs, makes the new
    build current, submits one more job and reads which build each job ran on. The jobs opened
    before stay on the old build, the one after runs on the new, and none is lost."""
    began = time.monotonic()
    entry = entry_of("rollout_workflow_worker")
    value_s, _ = bound_s(entry)
    out = Outcome()
    with live() as surfaces, contextlib.chdir(REPO_ROOT):
        harness = Harness(surfaces.cluster.context)
        loop = surfaces.loop
        old = loop.run_until_complete(versioning.current(surfaces.workflows))
        new = new_build_id()
        out.see(f"build {old} is current, deploying build {new} of this tree beside it")
        loop.run_until_complete(harness.deploy(old, new))
        rolled = False
        try:
            before = [surfaces.submit(HOLD_S, seed=n) for n in range(1, OPEN_JOBS + 1)]
            seen = surfaces.cluster.wait_for(
                open_with_one_running(surfaces, before),
                schedule_to_start_s() + WAIT_FACTOR * value_s,
            )
            out.see(f"{len(before)} jobs open: {seen.detail}")
            injected = time.monotonic()
            loop.run_until_complete(versioning.set_current(surfaces.workflows, new))
            rolled = True
            after = surfaces.submit(HOLD_S, seed=OPEN_JOBS + 1)
            try:
                seen = surfaces.cluster.wait_for(
                    pinned_to(surfaces, after, new), WAIT_FACTOR * value_s
                )
                out.recovery_s = time.monotonic() - injected
                out.see(f"{seen.detail} after {out.recovery_s:.1f} s")
            except DeadlineExceeded as late:
                out.failed.append(f"the job after the rollout never ran on the new build: {late}")
            out.held = {"no_job_lost": True, "no_job_doubled": True}
            for job in [*before, after]:
                settle_job = Outcome()
                settle(surfaces, entry, job, settle_job)
                out.lines += settle_job.lines
                out.failed += settle_job.failed
                for name, ok in settle_job.held.items():
                    if name in out.held:
                        out.held[name] = out.held[name] and ok
            for job in before:
                built = build_of(surfaces, job)
                status = surfaces.status(job)["status"]
                out.expect(
                    status == "succeeded" and built == old,
                    f"a job opened before the rollout succeeds on build {old}",
                    f"job {job.job_id} {status} on build {built}",
                )
            built = build_of(surfaces, after)
            out.expect(
                surfaces.status(after)["status"] == "succeeded" and built == new,
                f"the job submitted after the rollout succeeds on build {new}",
                f"job {after.job_id} {surfaces.status(after)['status']} on build {built}",
            )
        finally:
            if rolled or loop.run_until_complete(versioning.current(surfaces.workflows)) == new:
                for job in surfaces.jobs:
                    with contextlib.suppress(DeadlineExceeded):
                        surfaces.cluster.wait_for(
                            ended(surfaces, job), HOLD_S + WAIT_FACTOR * value_s
                        )
            try:
                put_back(surfaces, harness, old, new, out)
            except Exception as error:
                out.failed.append(f"cleanup: the cluster was not put back: {error}")
    declared(entry, out)
    finish(entry, out, began)


def rollout_pool_worker() -> None:
    """Restarts every pool worker deployment while a job runs and reads that its simulate task
    finished, or ended worker_shutdown and ran again, that the replaced pods are ready and that the
    job succeeded once."""
    began = time.monotonic()
    entry = entry_of("rollout_pool_worker")
    value_s, _ = bound_s(entry)
    out = Outcome()
    with live() as surfaces:
        job = surfaces.submit(HOLD_S)
        seen = surfaces.cluster.wait_for(running(surfaces, job), schedule_to_start_s())
        number, pod = surfaces.running_pod(job)
        out.see(f"{seen.detail}, rolling {', '.join(POOL_WORKERS)}")
        injected = time.monotonic()
        for name in POOL_WORKERS:
            surfaces.cluster.rollout_restart(f"{WORKERS}/{name}")
        try:
            ready = surfaces.cluster.wait_for(
                one_ready_each(surfaces), WAIT_FACTOR * value_s + 300.0
            )
            out.recovery_s = time.monotonic() - injected
            out.expect(
                True, "the replaced pods are ready", f"{ready.detail} after {out.recovery_s:.1f} s"
            )
        except DeadlineExceeded as late:
            out.expect(False, "the replaced pods are ready", str(late))
        settle(surfaces, entry, job, out)
        first = next((a for a in surfaces.attempts(job) if a.number == number), None)
        verdict = first.ended if first else "missing"
        out.expect(
            verdict in ("completed", "failed:worker_shutdown"),
            "the running task finishes or ends worker_shutdown and runs again",
            f"first attempt {first.identity if first else number} ended {verdict}; attempts: "
            f"{describe(surfaces.attempts(job))}",
        )
        out.see("cleanup: nothing to restore, the rolled deployments settled on their new pods")
    declared(entry, out)
    finish(entry, out, began)
