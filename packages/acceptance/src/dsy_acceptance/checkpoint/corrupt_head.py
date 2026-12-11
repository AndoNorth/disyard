"""The corrupt head scenario: the checkpoint the next attempt would resume from has one byte
flipped after its worker is killed, so the resume falls back to the checkpoint before it and the
job still succeeds."""

import time

from dsy_clusterkit import WORKERS
from dsy_workflow.harness.cluster import TERMINAL

from ..failures.artifacts import store
from ..failures.execution.surfaces import SIMULATE, live
from . import KILL_AT, kubectl
from .worker_kill import (
    JOB_S,
    REPLACEMENT_S,
    STORE_ROLE,
    Result,
    history_of,
    pending_beat,
    running_beat,
    submit,
    wait,
)

FALLBACKS = 'sum(dsy_workflow_checkpoint_fallbacks_total{to="previous"})'
# Prometheus scrapes on an interval, so a count that moved shows up a little later.
SCRAPE_WAIT_S = 120.0


def head_of(details: dict | None) -> dict | None:
    """The checkpoint reference of the last heartbeat of an attempt, which is the newest the
    workflow holds for it."""
    return None if details is None else details.get("checkpoint")


def run() -> Result:
    out = Result()
    with live() as surfaces:
        before = surfaces.prom_sum(FALLBACKS)
        job = submit(surfaces)
        out.see(f"job {job.job_id}")
        pod, seen = wait(
            lambda: (b := running_beat(surfaces, job)) and b[1] >= KILL_AT and b,
            JOB_S,
            f"a heartbeat at progress {KILL_AT} of the simulate attempt",
        )
        out.see(f"killing pod {pod} hard at heartbeat progress {seen:.3f}")
        kubectl.delete_pod(WORKERS, pod, 0)
        # The killed attempt stays pending until its heartbeat timeout, so this beat is the last.
        beat = pending_beat(surfaces, job)
        head = head_of(beat[1] if beat else None)
        out.expect(head is not None, "the killed attempt's last heartbeat names a checkpoint")
        if head is None:
            return out
        damaged = store.damage(head["uri"], role=STORE_ROLE)
        out.see(f"flipped byte {damaged.byte} of the head {head['uri']}")
        try:
            kubectl.wait_replacement(WORKERS, SIMULATE, pod, REPLACEMENT_S)
            wait(
                lambda: surfaces.status(job)["status"] in TERMINAL | {"paused"},
                JOB_S,
                "the job to end or pause",
                every_s=5.0,
            )
            status = surfaces.status(job)["status"]
            out.see(f"job {status}")
            out.expect(status == "succeeded", "the job succeeded")
            resumed = [a for a in history_of(surfaces, job) if a.resumed_from]
            out.expect(bool(resumed), "an attempt resumed from a checkpoint")
            if resumed:
                used = resumed[0].resumed_from["uri"]
                out.see(f"the resume used {used}")
                out.expect(used != head["uri"], "the resume did not use the corrupt head")
            deadline = time.monotonic() + SCRAPE_WAIT_S
            while (after := surfaces.prom_sum(FALLBACKS)) - before < 1:
                if time.monotonic() > deadline:
                    break
                time.sleep(5.0)
            out.see(f"fallbacks to previous {before:g} -> {after:g}")
            out.expect(after - before == 1, 'the fallback counter to="previous" rose by 1')
        finally:
            store.restore(damaged, role=STORE_ROLE)
    return out
