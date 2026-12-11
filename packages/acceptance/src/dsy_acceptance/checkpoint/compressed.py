"""The compressed run: 30 simulated days of `paced_sim` finish in under an hour while a worker pod
dies once a simulated day, and the result is the one a straight run gives.

A graceful delete is the daily kill and every tenth is a hard one, which the heartbeat timeout
finds only after a minute; the hard ones are spread so the run keeps its margin under the line.
"""

import hashlib
import json
import time
from urllib.parse import urlsplit

import yaml
from dsy_clusterkit import WORKERS, store_credentials
from dsy_faults.bounds import REPO_ROOT
from dsy_kernel.summary import expected_summary
from dsy_storecheck.s3 import client as s3_client
from dsy_workflow.harness.cluster import TERMINAL

from ..clients import api, postgres, temporal
from ..e2e import TENANT
from ..failures.execution.surfaces import SIMULATE, Job, Surfaces, live
from . import kubectl
from .job import paced_args, paced_job, source_bundle
from .worker_kill import (
    BUNDLE,
    REPLACEMENT_S,
    STORE_ROLE,
    Result,
    history_of,
    running_beat,
    wait,
)

DAYS = 30
DAY_S = 86_400
SIM_SECONDS = DAYS * DAY_S
# Simulated seconds per real second: 30 days take 1,200 s of compute, 40 s a day.
PACE = 2_160
# The real checkpoint interval, floored at the heartbeat period: a shorter one recovers nothing
# more after a hard kill.
INTERVAL_S = 10
# A segment of 6 simulated hours, in real seconds.
SEGMENT_S = 6 * 3600 // PACE
# The line the run must stay under, in real seconds.
LINE_S = 3600
# The most that stands between a kill and the next progress mark: the pod restart, the warm-up and
# for a hard kill the heartbeat timeout.
STALL_S = 600.0
SEED = 1
LIMITS = REPO_ROOT / "contracts/job/limits.yaml"


def kill_days(days: int = DAYS) -> list[int]:
    """The day boundaries a pod is killed at: every one inside the run, so 29 of 30 days."""
    return list(range(1, days))


def is_hard(day: int) -> bool:
    """One kill in ten is hard, the 9th, 19th and 29th."""
    return day % 10 == 9


def mark(day: int, days: int = DAYS) -> float:
    """The progress of the end of `day`."""
    return day / days


def history_budget(profile: str = "ci") -> int:
    return yaml.safe_load(LIMITS.read_text())["profiles"][profile]["max_history_events"]


def straight_summary(seed: int = SEED, sim_seconds: int = SIM_SECONDS) -> dict:
    """The summary of the job's aggregate as a run without a kill writes it, computed on the host
    from the same state machine."""
    inputs = {"sim": {"workload": "paced_sim", "seed": seed, "args": paced_args(sim_seconds, PACE)}}
    return expected_summary("digest_list", {}, inputs)


def judge(out: Result, wall_s: float, kills: int, history: int, budget: int) -> None:
    out.expect(wall_s < LINE_S, f"{DAYS} simulated days ended in under {LINE_S} s")
    out.expect(kills >= len(kill_days()), f"at least {len(kill_days())} pods were killed")
    out.expect(history < budget, f"the history stayed under {budget} events")


def submit(surfaces: Surfaces) -> Job:
    source = surfaces.api.upload_source(source_bundle(BUNDLE))
    document = paced_job(
        source,
        seed=SEED,
        interval_s=INTERVAL_S,
        sim_seconds=SIM_SECONDS,
        pace=PACE,
        segment_s=SEGMENT_S,
        run_timeout_s=2 * LINE_S,
        retries=3,
    )
    key = api.batch_key("ckpt")
    job_id = surfaces.api.submit_one(document, key)
    row = postgres.job(surfaces.conn, job_id)
    job = Job(job_id, key, row, row.tenant if row else TENANT)
    surfaces.jobs.append(job)
    return job


def result_summary(surfaces: Surfaces, status: dict) -> dict:
    found = [r for r in status["results"] if r["producer"]["task"] == "agg"]
    summaries = [r for r in found if r["kind"] == "summary"]
    if len(summaries) != 1:
        raise ValueError(f"{len(summaries)} summary results of agg in the status, want 1")
    reference = summaries[0]
    parts = urlsplit(reference["uri"])
    client = s3_client(surfaces.objects, store_credentials()[STORE_ROLE])
    body = client.get_object(Bucket=parts.netloc, Key=parts.path.lstrip("/"))["Body"].read()
    if hashlib.sha256(body).hexdigest() != reference["sha256"]:
        raise ValueError(f"{reference['uri']} does not hash to {reference['sha256']}")
    return json.loads(body)


def next_beat(
    surfaces: Surfaces, job: Job, progress: float, avoiding: set[str]
) -> tuple[str, float]:
    """The pod and progress of the simulate attempt once it passes `progress`, on a pod that is not
    one already killed. A job that ends first is an error, because no kill is left to make."""

    def beat() -> tuple[str, float] | None:
        status = surfaces.status(job)["status"]
        if status in TERMINAL | {"paused"}:
            raise RuntimeError(f"the job {status} before progress {progress:.3f}")
        found = running_beat(surfaces, job)
        if found and found[0] not in avoiding and found[1] >= progress:
            return found
        return None

    return wait(beat, STALL_S + DAY_S / PACE, f"a beat at progress {progress:.3f}")


def run() -> Result:
    out = Result()
    expected = straight_summary()
    with live() as surfaces:
        job = submit(surfaces)
        began = time.monotonic()
        out.see(f"job {job.job_id}")
        killed: set[str] = set()
        hard = 0
        try:
            for day in kill_days():
                pod, seen = next_beat(surfaces, job, mark(day), killed)
                how = "hard" if is_hard(day) else "gracefully"
                out.see(f"day {day}: killing pod {pod} {how} at progress {seen:.3f}")
                kubectl.delete_pod(WORKERS, pod, 0 if is_hard(day) else None)
                killed.add(pod)
                hard += is_hard(day)
                kubectl.wait_replacement(WORKERS, SIMULATE, pod, REPLACEMENT_S)
        except (RuntimeError, TimeoutError) as error:
            out.expect(False, f"every daily kill was made: {error}")
        wait(
            lambda: surfaces.status(job)["status"] in TERMINAL | {"paused"},
            LINE_S,
            "the job to end or pause",
            every_s=5.0,
        )
        wall_s = time.monotonic() - began
        status = surfaces.status(job)
        out.see(f"job {status['status']} after {wall_s:.0f} s, {len(killed)} kills, {hard} hard")
        out.expect(status["status"] == "succeeded", "the job succeeded")
        attempts = history_of(surfaces, job)
        resumed = [a for a in attempts if a.resumed_from]
        out.see(f"{len(attempts)} attempts, {len(resumed)} resumed from a checkpoint")
        events = surfaces.loop.run_until_complete(temporal.history(surfaces.workflows, job.job_id))
        budget = history_budget()
        out.see(f"history {len(events)} events of {budget}")
        judge(out, wall_s, len(killed), len(events), budget)
        if status["status"] == "succeeded":
            summary = result_summary(surfaces, status)
            out.see(f"digest {summary['digests'][0]['digest']}")
            out.expect(summary == expected, "the summary equals the straight run's")
    return out
