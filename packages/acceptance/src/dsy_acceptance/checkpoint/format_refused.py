"""The format refusal scenario: a paused job holds a checkpoint of format 1, a patch whose module
reads only format 2 is refused and the job stays paused with no guest started, and a patch that
reads both formats resumes it to success.

The worker makes the format check, so the refused resume places the task and runs one attempt,
which ends at the check before the guest starts."""

from dsy_workflow.harness.cluster import TERMINAL
from dsy_workflow.taskpath import FORMAT_UNREADABLE

from ..e2e.control import control_call, kept_checkpoint
from ..failures.execution.surfaces import live
from . import KILL_AT, history
from .job import paced_job, source_bundle
from .patch_resume import pause_reason
from .worker_kill import (
    JOB_S,
    Result,
    history_of,
    pending_beat,
    submit,
    wait,
)

BUNDLE = "checkpoint-e2e-format"
NEWER_ONLY = {"reads": [2], "writes": [2]}
BOTH = {"reads": [1, 2], "writes": [1]}
REFUSAL = "CHECKPOINT_FORMAT_UNREADABLE"
REASON = "checkpoint-format-unreadable"
PAUSE_S = 120.0


def refused(answer: dict) -> bool:
    """Whether a status answer shows a paused job whose last resume the workflow refused because
    the patched module cannot read the checkpoint format."""
    detail = answer.get("detail") or {}
    return answer["status"] == "paused" and detail.get("last_refusal") == REFUSAL


def ran_no_guest(attempts: list[history.Attempt]) -> bool:
    """Whether the attempts of a refused resume are the one its worker ended at the format check,
    which comes before the guest starts."""
    return [a.ended for a in attempts] == [f"failed:{FORMAT_UNREADABLE}"]


def run() -> Result:
    out = Result()
    with live() as surfaces:
        act = control_call(surfaces.api)
        job = submit(surfaces)
        out.see(f"job {job.job_id}")
        # A heartbeat that names a checkpoint, so the pause has one to keep.
        wait(
            lambda: (
                (b := pending_beat(surfaces, job))
                and b[1].get("checkpoint")
                and (b[1].get("progress") or 0) >= KILL_AT / 2
            ),
            JOB_S,
            "a heartbeat that names a checkpoint",
        )
        act(job.job_id, "pause")
        paused = wait(
            lambda: (a := surfaces.status(job))["status"] == "paused" and a,
            PAUSE_S,
            "the job to pause",
            every_s=2.0,
        )
        kept = kept_checkpoint(paused)
        out.expect(kept is not None, "the paused task kept a checkpoint")
        attempts = len(history_of(surfaces, job))
        out.see(f"paused with {kept and kept['uri']} after {attempts} attempts")

        unreadable = surfaces.api.upload_source(source_bundle(BUNDLE + "-v2", formats=NEWER_ONLY))
        act(job.job_id, "resume", paced_job(unreadable))
        answer = wait(
            lambda: (a := surfaces.status(job)) and refused(a) and a,
            PAUSE_S,
            "the resume to be refused",
            every_s=2.0,
        )
        out.see(f"job {answer['status']}, last refusal {answer['detail'].get('last_refusal')}")
        out.expect(refused(answer), f"the status shows paused with {REFUSAL}")
        reason = pause_reason(surfaces.events(job))
        out.see(f"pause reason {reason}")
        out.expect(reason == REASON, f"the pause reason is {REASON}")
        tried = history_of(surfaces, job)[attempts:]
        out.see(f"the refused resume ran {', '.join(a.ended for a in tried) or 'no attempt'}")
        out.expect(ran_no_guest(tried), "the refused resume started no guest")
        out.expect(kept_checkpoint(answer) == kept, "the refused resume kept the paused checkpoint")

        readable = surfaces.api.upload_source(source_bundle(BUNDLE + "-both", formats=BOTH))
        act(job.job_id, "resume", paced_job(readable))
        wait(
            lambda: surfaces.status(job)["status"] in TERMINAL,
            JOB_S,
            "the patched job to end",
            every_s=5.0,
        )
        status = surfaces.status(job)["status"]
        out.see(f"job {status}")
        out.expect(status == "succeeded", "the job succeeded after a patch that reads both formats")
        resumed = [a for a in history_of(surfaces, job) if a.resumed_from]
        out.expect(bool(resumed), "an attempt resumed from the kept checkpoint")
        if resumed and kept:
            out.expect(
                resumed[-1].resumed_from["uri"] == kept["uri"],
                "the resume started from the checkpoint the pause kept",
            )
    return out
