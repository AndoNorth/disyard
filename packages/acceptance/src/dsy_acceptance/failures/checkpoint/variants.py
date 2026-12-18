"""The checkpoint scenarios that need the failure library: Temporal down while a checkpointed task
runs, a rollout and random kills under it, a pause held across a Temporal outage, and a patch that
cannot read the checkpoint format refused under load.

Each loss is read in real seconds as the time between the checkpoint a takeover resumed from and the
moment its worker stopped, which is what the bound `interval_s + heartbeat_s` of the entry limits.
"""

import os
import random
import secrets
import threading
import time
import urllib.error
import urllib.request

from dsy_clusterkit import WORKERS
from dsy_faults.bounds import bound_s, resolve
from dsy_faults.cluster import Observation, State
from dsy_faults.kube import KubeCluster
from dsy_workflow.harness.cluster import TERMINAL

from ...checkpoint import INTERVAL_S, KILL_AT, REAL_S, format_refused, pods
from ...checkpoint.compressed import committed_at, takeover
from ...checkpoint.worker_kill import (
    JOB_S,
    REPLACEMENT_S,
    checkpoint_progress_of,
    history_of,
    pending_beat,
    running_beat,
    submit,
    wait,
)
from ...clients import postgres, temporal
from ...e2e import CONTROL_API, DISPATCH
from ...e2e.control import control_call, kept_checkpoint
from ..engines.outage import FRACTION
from ..execution.surfaces import SIMULATE, SIMULATE_DEPLOYMENT, Job, Surfaces, live
from ..execution.worker import Outcome, entry_of, finish
from . import harness

TEMPORAL = "dsy-infra/temporal-frontend"
# A cold frontend takes minutes to answer, so the restore waits well past the outage.
RESTORE_S = 600.0
PAUSE_S = 180.0
# Where the kills of a random run may fall, as a progress: not so early that no checkpoint exists
# and not so late that the resumed attempt has nothing left to repeat.
KILL_FROM = 0.1
KILL_TO = 0.8
SEED_ENV = "DSY_CKPT_SEED"
# The jobs that hold the simulate slot while a patch is refused.
LOAD_JOBS = 4
LOAD_HOLD_S = 45


class Printed(Outcome):
    """An outcome that says each line as it is seen, so a scenario that raises leaves its trail in
    the log."""

    def see(self, text: str) -> None:
        super().see(text)
        print(text, flush=True)

    def expect(self, ok: bool, expectation: str, saw: str) -> None:
        super().expect(ok, expectation, saw)
        print(("ok   " if ok else "FAIL ") + saw, flush=True)


def job_of(surfaces: Surfaces, job_id: str) -> Job:
    row = postgres.job(surfaces.conn, job_id)
    job = Job(job_id, "", row, row.tenant)
    surfaces.jobs.append(job)
    return job


def lost_s(resumed_commit: float | None, stopped_at: float, real_s: float = REAL_S) -> float:
    """Seconds of guest work no checkpoint held when the worker stopped: all of the run when the
    takeover started over, nothing when the checkpoint was committed after the stop, as a
    graceful shutdown's final one is."""
    if resumed_commit is None:
        return real_s
    return max(0.0, stopped_at - resumed_commit)


def after_timeout(attempts: list) -> tuple | None:
    """The first attempt Temporal timed out and the attempt after it, for a stop that leaves the pod
    in place, as an outage does."""
    for found, following in zip(attempts, attempts[1:], strict=False):
        if found.ended.startswith("timed_out"):
            return found, following
    return None


def takeover_loss_s(
    surfaces: Surfaces, job: Job, pod: str | None, stopped_at: float
) -> float | None:
    """The seconds the stop of `pod` lost, None until Temporal scheduled the takeover attempt. The
    reference is read at once, because the checkpoint client keeps only the newest two."""
    attempts = history_of(surfaces, job)
    found = after_timeout(attempts) if pod is None else takeover(attempts, pod)
    if found is None:
        return None
    resumed = found[1].resumed_from
    return lost_s(None if resumed is None else committed_at(surfaces, resumed), stopped_at)


def await_takeover(
    surfaces: Surfaces,
    job: Job,
    pod: str,
    stopped_at: float,
    out: Outcome,
    timeout_s: float = 300.0,
) -> float:
    """The loss of the stop of `pod`, or a failure that names the attempts Temporal shows."""
    try:
        # `wait` ends on a truthy value and a graceful stop loses 0.0: the loss travels in a list.
        return wait(
            lambda: (
                [x] if (x := takeover_loss_s(surfaces, job, pod, stopped_at)) is not None else None
            ),
            timeout_s,
            "takeover",
        )[0]
    except TimeoutError:
        shown = "; ".join(f"a{a.number} on {a.pod} {a.ended}" for a in history_of(surfaces, job))
        out.see(f"no attempt took over from {pod}: {shown}")
        raise


def kill_count(real_s: float = REAL_S, interval_s: float = INTERVAL_S) -> int:
    """Three kills in the run's length measured in checkpoint intervals, at least one."""
    return max(1, int(real_s // (3 * interval_s)))


def kill_states(seed: int, kills: int) -> list[tuple[float, bool]]:
    """The progress each kill waits for and whether it is hard, one per equal slice of the span so
    the marks rise, the same for one seed."""
    rng = random.Random(seed)
    width = (KILL_TO - KILL_FROM) / kills
    return [
        (round(KILL_FROM + width * (i + rng.random()), 3), rng.random() < 0.5) for i in range(kills)
    ]


def seed_of(environ=os.environ) -> int:
    return int(environ[SEED_ENV]) if environ.get(SEED_ENV) else secrets.randbits(32)


def answering() -> bool:
    for base in (CONTROL_API, DISPATCH):
        try:
            with urllib.request.urlopen(f"{base}/readyz", timeout=5) as answer:
                if answer.status != 200:
                    return False
        except (urllib.error.URLError, OSError):
            return False
    return True


def outage(cluster: KubeCluster, out: Outcome, seconds: float) -> tuple[float, float]:
    """Scales the Temporal frontend to zero for `seconds`, scales it back and waits for the APIs
    to answer. Returns when the outage began and ended, in epoch seconds."""
    cluster.scale(TEMPORAL, 0)
    began = time.time()
    out.see(f"temporal frontend scaled to zero for {seconds:.0f} s")
    try:
        time.sleep(seconds)
    finally:
        cluster.scale(TEMPORAL, 1)
        cluster.wait_for(
            State("the APIs answer /readyz", lambda: Observation(answering(), "not ready")),
            RESTORE_S,
        )
    ended = time.time()
    out.see(f"cleanup: temporal frontend back after {ended - began:.0f} s, the APIs answer")
    return began, ended


def timed_out_at(surfaces: Surfaces, job: Job) -> float | None:
    """When Temporal first timed out a run_task attempt of the job, in epoch seconds."""
    events = surfaces.loop.run_until_complete(temporal.history(surfaces.workflows, job.job_id))
    for event in events:
        if event.HasField("activity_task_timed_out_event_attributes"):
            return event.event_time.ToNanoseconds() / 1e9
    return None


def ended(surfaces: Surfaces, job: Job) -> str:
    wait(
        lambda: surfaces.status(job)["status"] in TERMINAL | {"paused"},
        JOB_S,
        "the job to end or pause",
        every_s=5.0,
    )
    return surfaces.status(job)["status"]


def conclude(entry, out: Outcome, began: float, surfaces: Surfaces, job: Job, lost: float | None):
    """Reads the invariants of the job, answers the loss one by the loss against the bound, and
    writes the record."""
    value_s, _ = bound_s(entry)
    out.recovery_s = lost
    out.held = harness.read_held(surfaces, job.job_id)
    out.held[harness.LOSS] = lost is not None and lost <= value_s
    out.held = {name: out.held[name] for name in entry.invariants}
    finish(entry, out, began)


def engine_outage() -> None:
    began = time.monotonic()
    entry = entry_of("ckpt_engine_outage")
    value_s, _ = bound_s(entry)
    seconds = resolve(entry)["heartbeat_s"].value * FRACTION["long"]
    out = Printed()
    cluster = KubeCluster()
    with live() as surfaces:
        job = submit(surfaces)
        out.see(f"job {job.job_id}")
        pod, seen = wait(
            lambda: (b := running_beat(surfaces, job)) and b[1] >= KILL_AT and b,
            JOB_S,
            f"a heartbeat at progress {KILL_AT}",
        )
        out.see(f"pod {pod} at heartbeat progress {seen:.3f}, taking Temporal down")
        # The forwards die with the frontend, so the job is read again on new ones and must not be
        # cancelled when these close.
        surfaces.jobs.clear()
    outage(cluster, out, seconds)
    with live() as surfaces:
        job = job_of(surfaces, job.job_id)
        status = ended(surfaces, job)
        out.expect(status == "succeeded", "the job succeeded", f"job {status}")
        stopped = timed_out_at(surfaces, job)
        lost = 0.0
        if stopped is None:
            out.see("no attempt timed out: the attempt outlived the outage")
        else:
            lost = await_takeover(surfaces, job, None, stopped, out)
        out.expect(
            lost <= value_s,
            "at most one interval plus one heartbeat period is lost",
            f"lost {lost:.0f} s, allowed {value_s:.0f} s",
        )
        conclude(entry, out, began, surfaces, job, lost)


def rollout() -> None:
    began = time.monotonic()
    entry = entry_of("ckpt_rollout")
    value_s, _ = bound_s(entry)
    out = Printed()
    with live() as surfaces:
        job = submit(surfaces)
        out.see(f"job {job.job_id}")
        pod, seen = wait(
            lambda: (b := running_beat(surfaces, job)) and b[1] >= KILL_AT and b,
            JOB_S,
            f"a heartbeat at progress {KILL_AT}",
        )
        out.see(f"pod {pod} at heartbeat progress {seen:.3f}, restarting the simulate deployment")
        stopped = time.time()
        surfaces.cluster.rollout_restart(SIMULATE_DEPLOYMENT)
        pods.wait_replacement(WORKERS, SIMULATE, pod, REPLACEMENT_S, surfaces.cluster)
        status = ended(surfaces, job)
        out.expect(status == "succeeded", "the job succeeded", f"job {status}")
        attempts = history_of(surfaces, job)
        first = attempts[0]
        out.expect(
            first.ended == "failed:worker_shutdown",
            "the old attempt ended on the shutdown",
            f"first attempt ended {first.ended}",
        )
        resumed = next((a for a in attempts if a.resumed_from), None)
        out.expect(
            resumed is not None and first.handed_over == resumed.resumed_from,
            "the task resumed from the final checkpoint of the old attempt",
            f"resumed from {resumed and resumed.resumed_from and resumed.resumed_from['uri']}",
        )
        lost = await_takeover(surfaces, job, pod, stopped, out)
        out.expect(lost <= value_s, "the rollout lost no more than the bound", f"lost {lost:.0f} s")
        conclude(entry, out, began, surfaces, job, lost)


def random_kills() -> None:
    began = time.monotonic()
    entry = entry_of("ckpt_random_kills")
    value_s, _ = bound_s(entry)
    out = Printed()
    seed = seed_of()
    kills = kill_count()
    states = kill_states(seed, kills)
    out.see(f"seed {seed}: {kills} kills at progress {[m for m, _ in states]}")
    print(f"seed {seed}", flush=True)
    losses: list[float] = []
    with live() as surfaces:
        job = submit(surfaces)
        out.see(f"job {job.job_id}")
        killed: set[str] = set()
        for number, (mark, hard) in enumerate(states, 1):
            pod, seen = wait(
                lambda mark=mark: (
                    (b := running_beat(surfaces, job)) and b[0] not in killed and b[1] >= mark and b
                ),
                JOB_S,
                f"a beat at progress {mark} on a pod not yet killed",
            )
            stopped = time.time()
            pods.delete_pod(WORKERS, pod, 0 if hard else None, surfaces.cluster)
            killed.add(pod)
            pods.wait_replacement(WORKERS, SIMULATE, pod, REPLACEMENT_S, surfaces.cluster)
            lost = await_takeover(surfaces, job, pod, stopped, out)
            losses.append(lost)
            out.expect(
                lost <= value_s,
                f"kill {number} lost at most the bound",
                f"kill {number} {'hard' if hard else 'graceful'} at progress {seen:.3f}: "
                f"lost {lost:.0f} s, allowed {value_s:.0f} s",
            )
        status = ended(surfaces, job)
        out.expect(status == "succeeded", "the job succeeded", f"job {status}")
        out.expect(
            len(losses) == kills, "every kill was made", f"{len(losses)} of {kills} kills made"
        )
        conclude(entry, out, began, surfaces, job, max(losses, default=None))


def pause_resume() -> None:
    began = time.monotonic()
    entry = entry_of("ckpt_pause_resume")
    value_s, _ = bound_s(entry)
    seconds = resolve(entry)["heartbeat_s"].value * FRACTION["long"]
    out = Printed()
    cluster = KubeCluster()
    with live() as surfaces:
        act = control_call(surfaces.api)
        job = submit(surfaces)
        out.see(f"job {job.job_id}")
        wait(
            lambda: (
                (b := pending_beat(surfaces, job))
                and b[1].get("checkpoint")
                and (b[1].get("progress") or 0) >= KILL_AT / 2
            ),
            JOB_S,
            "a heartbeat that names a checkpoint",
        )
        stopped = time.time()
        act(job.job_id, "pause")
        samples: list[tuple[str, bool]] = []

        def paused() -> dict | None:
            answer = surfaces.status(job)
            samples.append((answer["status"], surfaces.running_pod(job) is not None))
            return answer if answer["status"] == "paused" else None

        answer = wait(paused, PAUSE_S, "the job to pause", every_s=1.0)
        kept = kept_checkpoint(answer)
        out.expect(kept is not None, "the paused task kept a checkpoint", f"kept {kept}")
        early = [s for s in samples if s == ("paused", True)]
        out.expect(
            not early,
            "the slot is released only once the job is quiescent",
            f"{len(samples)} reads of the pause, {len(early)} paused with an attempt running",
        )
        surfaces.jobs.clear()
        job_id = job.job_id
    outage(cluster, out, seconds)
    with live() as surfaces:
        job = job_of(surfaces, job_id)
        answer = surfaces.status(job)
        out.expect(
            answer["status"] == "paused",
            "the job is still paused after the outage",
            f"job {answer['status']}",
        )
        control_call(surfaces.api)(job_id, "resume")
        status = ended(surfaces, job)
        out.expect(status == "succeeded", "the job succeeded after the resume", f"job {status}")
        resumed = next((a for a in history_of(surfaces, job) if a.resumed_from), None)
        out.expect(
            resumed is not None and kept is not None and resumed.resumed_from["uri"] == kept["uri"],
            "the job resumed from the checkpoint the pause kept",
            f"resumed from {resumed and resumed.resumed_from and resumed.resumed_from['uri']}",
        )
        progress = checkpoint_progress_of(surfaces, kept) if kept else 0.0
        out.see(f"the kept checkpoint is at progress {progress:.3f}")
        lost = lost_s(committed_at(surfaces, kept) if kept else None, stopped)
        out.expect(lost <= value_s, "the pause lost no more than the bound", f"lost {lost:.0f} s")
        conclude(entry, out, began, surfaces, job, lost)


def under_load(run):
    """`run`, while other jobs hold the simulate slot, and its result with a line saying so."""

    def loaded():
        errors: list[BaseException] = []
        submitted: list[int] = []

        def load() -> None:
            try:
                with live() as surfaces:
                    jobs = surfaces.submit_many(LOAD_HOLD_S, LOAD_JOBS)
                    submitted.append(len(jobs))
                    wait(
                        lambda: all(surfaces.ended(j) for j in jobs), JOB_S, "the load jobs to end"
                    )
            except BaseException as error:
                errors.append(error)

        thread = threading.Thread(target=load)
        thread.start()
        try:
            result = run()
        finally:
            thread.join()
        result.see(f"{submitted[0] if submitted else 0} load jobs of {LOAD_HOLD_S} s ran beside it")
        result.expect(not errors, f"the load ran: {errors[0] if errors else ''}")
        return result

    return loaded


# The refused resume places the task and runs an attempt to the format check, so under load it waits
# behind the load jobs for the slot, longer than the 2 minutes the scenario gives it alone.
LOADED_PAUSE_S = 900.0


def state_layout_change() -> None:
    alone = format_refused.PAUSE_S
    format_refused.PAUSE_S = LOADED_PAUSE_S
    try:
        harness.record_result("ckpt_state_layout_change", under_load(format_refused.run))
    finally:
        format_refused.PAUSE_S = alone
