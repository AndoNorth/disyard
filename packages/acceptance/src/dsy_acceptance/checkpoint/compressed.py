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
from dsy_workflow.budgets import INFRA_RETRIES
from dsy_workflow.harness.cluster import TERMINAL

from ..clients import api, postgres, temporal
from ..e2e import TENANT
from ..failures.execution.surfaces import SIM, SIMULATE, Job, Surfaces, live
from . import kubectl
from .job import paced_args, paced_job, source_bundle
from .progress import Loss, allowance, heartbeat_period_s
from .worker_kill import (
    BUNDLE,
    REPLACEMENT_S,
    STORE_ROLE,
    Result,
    checkpoint_progress_of,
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


def hold_s(day: int) -> float:
    """Real seconds a kill waits after the checkpoint that showed the day's progress. The beat
    that shows it arrives within a second of the checkpoint it carries, so a kill at once loses
    almost nothing. A hard kill waits half an interval, so the checkpoint it resumes from is behind
    it and the loss it reads is not near zero by construction."""
    return INTERVAL_S / 2 if is_hard(day) else 0.0


def history_budget(profile: str = "ci") -> int:
    return yaml.safe_load(LIMITS.read_text())["profiles"][profile]["max_history_events"]


def straight_summary(seed: int = SEED, sim_seconds: int = SIM_SECONDS) -> dict:
    """The summary of the job's aggregate as a run without a kill writes it, computed on the host
    from the same state machine."""
    inputs = {"sim": {"workload": "paced_sim", "seed": seed, "args": paced_args(sim_seconds, PACE)}}
    return expected_summary("digest_list", {}, inputs)


def loss_bound() -> float:
    """The most progress one kill may lose: one interval plus one heartbeat period of the run's
    real length."""
    return allowance(INTERVAL_S, heartbeat_period_s(), SIM_SECONDS / PACE)


def largest_loss(losses: list[Loss]) -> Loss | None:
    return max(losses, key=lambda loss: loss.lost, default=None)


def judge(
    out: Result,
    wall_s: float,
    kills: int,
    history: int,
    budget: int,
    losses: list[Loss],
    infra_left: int,
    infra_cap: int,
) -> None:
    out.expect(wall_s < LINE_S, f"{DAYS} simulated days ended in under {LINE_S} s")
    out.expect(kills >= len(kill_days()), f"at least {len(kill_days())} pods were killed")
    out.expect(history < budget, f"the history stayed under {budget} events")
    out.expect(len(losses) == kills, f"the progress lost was read for each of the {kills} kills")
    worst = largest_loss(losses)
    bound = loss_bound()
    out.expect(
        worst is not None and worst.lost <= bound,
        f"no kill lost more than one interval plus one heartbeat period, {bound:.4f} of the job",
    )
    out.expect(
        worst is not None and worst.lost > 0,
        "a kill away from its checkpoint lost some progress, so the loss was measured",
    )
    out.expect(
        infra_left == infra_cap,
        f"the infrastructure cap stayed unspent, {infra_left} of {infra_cap} retries left",
    )


def takeover(attempts: list, pod: str) -> tuple | None:
    """The last attempt that ran on the killed `pod` and the attempt after it, once Temporal
    scheduled that (it is in the history as soon as it is scheduled, before it has a pod).

    A graceful delete ends its attempt `stopped` like a segment end, so the kill is told by its
    pod and not by how the attempt ended."""
    ran = [i for i, a in enumerate(attempts) if a.pod == pod]
    if not ran or ran[-1] + 1 >= len(attempts):
        return None
    return attempts[ran[-1]], attempts[ran[-1] + 1]


def lost_progress(killed_at: float, committed_at: float) -> float:
    """The progress the guest made between the commit of the checkpoint a takeover resumed from
    and the kill, as the share of the run it took at the run's pace. A checkpoint committed after
    the kill, as a graceful shutdown's final one is, lost nothing."""
    return max(0.0, killed_at - committed_at) * PACE / SIM_SECONDS


def committed_at(surfaces: Surfaces, reference: dict) -> float:
    """When the object store committed the checkpoint, to the second."""
    parts = urlsplit(reference["uri"])
    client = s3_client(surfaces.objects, store_credentials()[STORE_ROLE])
    head = client.head_object(Bucket=parts.netloc, Key=parts.path.lstrip("/"))
    return head["LastModified"].timestamp()


def kill_loss(surfaces: Surfaces, attempts: list, pod: str, killed_at: float) -> Loss | None:
    """The progress the kill of `pod`, made at `killed_at` (epoch seconds), lost, or None until the
    takeover attempt is scheduled.

    The loss is the time since the commit of the checkpoint resumed from, not a difference of
    heartbeat progress: the heartbeat details change only when a checkpoint is delivered, so the
    last beat always equals the checkpoint and the difference reads zero for every kill.
    The reference must be read at once: the checkpoint client keeps only the newest two, and the
    takeover writes two more within 20 s."""
    found = takeover(attempts, pod)
    if found is None:
        return None
    _, resumed = found
    if resumed.resumed_from is None:
        return Loss(1.0, 0.0)
    progress = checkpoint_progress_of(surfaces, resumed.resumed_from)
    lost = lost_progress(killed_at, committed_at(surfaces, resumed.resumed_from))
    return Loss(progress + lost, progress)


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
        losses: list[Loss] = []
        hard = 0
        try:
            for day in kill_days():
                pod, seen = next_beat(surfaces, job, mark(day), killed)
                how = "hard" if is_hard(day) else "gracefully"
                out.see(f"day {day}: killing pod {pod} {how} at progress {seen:.3f}")
                time.sleep(hold_s(day))
                killed_at = time.time()
                kubectl.delete_pod(WORKERS, pod, 0 if is_hard(day) else None)
                killed.add(pod)
                hard += is_hard(day)
                kubectl.wait_replacement(WORKERS, SIMULATE, pod, REPLACEMENT_S)
                loss = wait(
                    lambda killed_at=killed_at, pod=pod: kill_loss(
                        surfaces, history_of(surfaces, job), pod, killed_at
                    ),
                    STALL_S,
                    f"the attempt that took over from {pod}",
                )
                losses.append(loss)
                out.see(f"day {day}: lost {losses[-1].lost:.4f}")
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
        worst = largest_loss(losses)
        if worst:
            out.see(
                f"largest lost progress {worst.lost:.4f} of {len(losses)} kills, "
                f"allowed {loss_bound():.4f}"
            )
        infra_left = surfaces.tasks(job)[SIM]["infra_left"]
        out.see(f"infrastructure retries left {infra_left} of {INFRA_RETRIES}")
        judge(out, wall_s, len(killed), len(events), budget, losses, infra_left, INFRA_RETRIES)
        if status["status"] == "succeeded":
            summary = result_summary(surfaces, status)
            out.see(f"digest {summary['digests'][0]['digest']}")
            out.expect(summary == expected, "the summary equals the straight run's")
    return out
