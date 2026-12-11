"""The worker kill scenario: the simulate pod of a checkpointing job dies half way, hard or after a
graceful delete, and the job must resume from a checkpoint and succeed.

A hard kill loses at most one checkpoint interval plus one heartbeat period of the guest's
progress; a graceful delete lets the worker stop the guest on its last checkpoint, which loses none.
Every wait ends on an observed state with a deadline, never a fixed sleep.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from dsy_clusterkit import WORKERS, store_credentials
from dsy_storecheck.s3 import client as s3_client
from dsy_workflow.harness.cluster import TERMINAL
from temporalio.service import RPCError

from ..clients import api, postgres, temporal
from ..e2e import TENANT
from ..failures.execution.surfaces import SIM, SIMULATE, Job, Surfaces, live
from . import INTERVAL_S, KILL_AT, REAL_S, history, kubectl
from .job import paced_job, source_bundle
from .progress import Loss, allowance, checkpoint_progress, heartbeat_period_s, heartbeat_progress

BUNDLE = "checkpoint-e2e"
STORE_ROLE = "admin"
# The job runs REAL_S, repeats what a kill lost and waits a heartbeat timeout for a hard kill.
JOB_S = 3 * REAL_S
REPLACEMENT_S = 300.0


@dataclass
class Result:
    """What the scenario read, and what an expectation missed."""

    lines: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)

    def see(self, line: str) -> None:
        self.lines.append(line)
        print(line, flush=True)

    def expect(self, ok: bool, expectation: str) -> None:
        if not ok:
            self.failed.append(expectation)
            self.see(f"FAIL {expectation}")


def wait(check: Callable[[], Any], timeout_s: float, what: str, every_s: float = 1.0) -> Any:
    """The first truthy value of `check`, polled until the deadline. It is synchronous because the
    checks drive Temporal on the loop of the surfaces, which a running loop would refuse."""
    deadline = time.monotonic() + timeout_s
    while not (value := check()):
        if time.monotonic() > deadline:
            raise TimeoutError(f"no {what} within {timeout_s:.0f} s")
        time.sleep(every_s)
    return value


def submit(
    surfaces: Surfaces,
    data: bytes | None = None,
    interval_s: int = INTERVAL_S,
    segment_s: int | None = None,
) -> Job:
    """Submits the paced job over `data`, checkpointing every `interval_s` real seconds, in
    segments of `segment_s` when given."""
    source = surfaces.api.upload_source(data if data is not None else source_bundle(BUNDLE))
    key = api.batch_key("ckpt")
    document = paced_job(source, interval_s=interval_s, segment_s=segment_s)
    job_id = surfaces.api.submit_one(document, key)
    row = postgres.job(surfaces.conn, job_id)
    job = Job(job_id, key, row, row.tenant if row else TENANT)
    surfaces.jobs.append(job)
    return job


def pending_beat(surfaces: Surfaces, job: Job) -> tuple[str, dict] | None:
    """The pod of the simulate attempt Temporal shows started and the details of the last
    heartbeat it holds for it, None while there is none. A killed attempt keeps its pending
    activity until the heartbeat timeout, so this is what the workflow resumes from."""
    try:
        described = surfaces.loop.run_until_complete(
            temporal.describe(surfaces.workflows, job.job_id)
        )
    except RPCError:
        return None
    for pending in described.raw_description.pending_activities:
        pod = pending.last_worker_identity.partition("@")[2]
        if pod.startswith("simulate-worker") and pending.heartbeat_details.payloads:
            return pod, json.loads(pending.heartbeat_details.payloads[0].data)
    return None


def running_beat(surfaces: Surfaces, job: Job) -> tuple[str, float] | None:
    """The pod of the simulate attempt and the progress of its last heartbeat, or None while no
    beat carries a progress."""
    beat = pending_beat(surfaces, job)
    if beat is None or (progress := heartbeat_progress(beat[1])) is None:
        return None
    return beat[0], progress


def checkpoint_progress_of(surfaces: Surfaces, reference: dict) -> float:
    """The progress recorded in the metadata object a checkpoint reference names."""
    parts = urlsplit(reference["uri"])
    client = s3_client(surfaces.objects, store_credentials()[STORE_ROLE])
    body = client.get_object(Bucket=parts.netloc, Key=parts.path.lstrip("/"))["Body"].read()
    return checkpoint_progress(body)


def run(graceful: bool) -> Result:
    out = Result()
    with live() as surfaces:
        job = submit(surfaces)
        out.see(f"job {job.job_id}")
        pod, seen = wait(
            lambda: (b := running_beat(surfaces, job)) and b[1] >= KILL_AT and b,
            JOB_S,
            f"a heartbeat at progress {KILL_AT} of the simulate attempt",
        )
        how = "gracefully" if graceful else "hard"
        out.see(f"killing pod {pod} {how} at heartbeat progress {seen:.3f}")
        kubectl.delete_pod(WORKERS, pod, None if graceful else 0)
        kubectl.wait_replacement(WORKERS, SIMULATE, pod, REPLACEMENT_S)
        # A paused job waits for a person, so it is an end here: the checks below say why it paused.
        wait(
            lambda: surfaces.status(job)["status"] in TERMINAL | {"paused"},
            JOB_S,
            "the job to end or pause",
            every_s=5.0,
        )
        status = surfaces.status(job)["status"]
        out.see(f"job {status}")
        out.expect(status == "succeeded", "the job succeeded")
        events = history_of(surfaces, job)
        first = events[0]
        out.see(f"first attempt a{first.number} ended {first.ended}, last beat {first.last_beat}")
        resumed = next((a for a in events if a.resumed_from), None)
        out.expect(resumed is not None, "an attempt resumed from a checkpoint")
        if resumed is None:
            return out
        resumed_progress = checkpoint_progress_of(surfaces, resumed.resumed_from)
        out.see(f"attempt a{resumed.number} resumed from {resumed.resumed_from['uri']}")
        out.see(f"the checkpoint is at progress {resumed_progress:.3f}")
        committed = [
            e for e in surfaces.events(job) if e.type.endswith(".task.checkpoint.committed.v1")
        ]
        out.see(f"{len(committed)} task.checkpoint.committed events")
        if graceful:
            out.expect(first.ended == "failed:worker_shutdown", "the attempt ended worker_shutdown")
            out.expect(
                first.handed_over == resumed.resumed_from,
                "the shutdown attempt's checkpoint is the one the next attempt resumed from",
            )
            loss = Loss(seen, resumed_progress)
            out.see(f"progress at the delete {seen:.3f}, resumed {resumed_progress:.3f}")
            out.see(f"lost {loss.lost:.3f}")
            out.expect(loss.lost == 0, "a graceful delete loses no progress")
        else:
            at_kill = heartbeat_progress(first.last_beat)
            loss = Loss(max(seen, at_kill or 0.0), resumed_progress)
            bound = allowance(INTERVAL_S, heartbeat_period_s(), REAL_S)
            out.see(f"progress at the kill {loss.at_kill:.3f}, resumed {resumed_progress:.3f}")
            out.see(f"lost {loss.lost:.3f}, allowed {bound:.3f}")
            out.expect(
                loss.lost <= bound,
                "a hard kill loses at most one interval plus one heartbeat period",
            )
    return out


def history_of(surfaces: Surfaces, job: Job) -> list[history.Attempt]:
    events = surfaces.loop.run_until_complete(temporal.history(surfaces.workflows, job.job_id))
    return history.attempts(events, SIM)
