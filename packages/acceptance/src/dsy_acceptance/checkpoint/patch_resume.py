"""The patch and resume scenario: a task that fails at 97 percent exhausts its retries and pauses
the job, a patched bundle resumes it, and the task finishes from a checkpoint near the failure.
"""

import json

from dsy_workflow.harness.cluster import TERMINAL

from ..e2e.control import control_call, kept_checkpoint
from ..failures.execution.surfaces import live
from . import history
from .fixture import FAIL_INTERVAL_S, RESUME_FLOOR, fail_at_97
from .job import paced_job, source_bundle
from .worker_kill import (
    JOB_S,
    Result,
    checkpoint_progress_of,
    history_of,
    submit,
    wait,
)

BUNDLE = "checkpoint-e2e-patch"
FIXED = "checkpoint-e2e-patched"


def pause_reason(events: list) -> str | None:
    """The reason of the newest job.paused event, None when it has none or the job never paused."""
    paused = [e for e in events if e.type == "dev.dsy.job.paused.v1"]
    if not paused:
        return None
    return json.loads(paused[-1].body).get("data", {}).get("reason")


def resumed_attempts(attempts: list[history.Attempt]) -> list[history.Attempt]:
    return [a for a in attempts if a.resumed_from]


def run() -> Result:
    out = Result()
    with live() as surfaces:
        job = submit(surfaces, source_bundle(BUNDLE, fail_at_97), FAIL_INTERVAL_S)
        out.see(f"job {job.job_id}")
        wait(
            lambda: surfaces.status(job)["status"] in TERMINAL | {"paused"},
            3 * JOB_S,
            "the failing job to end or pause",
            every_s=5.0,
        )
        answer = surfaces.status(job)
        out.see(f"job {answer['status']}")
        out.expect(answer["status"] == "paused", "the job paused")
        reason = pause_reason(surfaces.events(job))
        out.see(f"pause reason {reason}")
        out.expect(reason == "retries-exhausted", "the pause reason is retries-exhausted")
        kept = kept_checkpoint(answer)
        out.expect(kept is not None, "the paused task kept a checkpoint")
        if answer["status"] != "paused" or kept is None:
            return out
        kept_progress = checkpoint_progress_of(surfaces, kept)
        out.see(f"the paused task kept {kept['uri']} at progress {kept_progress:.3f}")
        out.expect(kept_progress >= RESUME_FLOOR, f"the kept checkpoint is at least {RESUME_FLOOR}")

        fixed = surfaces.api.upload_source(source_bundle(FIXED))
        patch = paced_job(fixed, interval_s=FAIL_INTERVAL_S)
        control_call(surfaces.api)(job.job_id, "resume", patch)
        out.see("resumed with the patched bundle")
        wait(
            lambda: surfaces.status(job)["status"] in TERMINAL | {"paused"},
            3 * JOB_S,
            "the patched job to end",
            every_s=5.0,
        )
        status = surfaces.status(job)["status"]
        out.see(f"job {status}")
        out.expect(status == "succeeded", "the job succeeded after the patched resume")
        resumed = resumed_attempts(history_of(surfaces, job))
        out.expect(bool(resumed), "an attempt resumed from a checkpoint")
        if resumed:
            out.see(f"attempt a{resumed[-1].number} resumed from {resumed[-1].resumed_from['uri']}")
            out.expect(
                resumed[-1].resumed_from["uri"] == kept["uri"],
                "the patched resume started from the checkpoint the pause kept",
            )
    return out
