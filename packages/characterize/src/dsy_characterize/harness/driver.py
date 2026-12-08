"""The driver of a row: N jobs, 100 in flight, workers on the host, a sample every 5 seconds.

The driver watches its own samples with the limit detector and stops the run at the first limit,
leaving the containers up for the caller to read before the stack is removed.
"""

import asyncio
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass, field

from temporalio.client import Client

from . import jobs
from .limit import Limit, Sample, disk_full, first_limit, oom_killed
from .temporal import NAMESPACE, Limits, Stack

IN_FLIGHT = 100
SAMPLE_INTERVAL_S = 5.0
# Jobs a worker needs a moment to pick up are not stalled yet; the detector asks for a full
# window, so a run is never stopped before STALL_WINDOW_S of load.
WORKER_START_S = 5.0


@dataclass
class Progress:
    started: int = 0
    completed: int = 0
    failed: int = 0
    in_flight: int = 0
    max_in_flight: int = 0
    completions: Counter = field(default_factory=Counter)
    latencies_s: list[float] = field(default_factory=list)


@dataclass
class RowResult:
    variant: str
    limits: Limits
    jobs: int
    result: str
    started: int
    completed: int
    failed: int
    in_flight_at_end: int
    max_in_flight: int
    doubled: int
    elapsed_s: float
    first_limit: Limit | None
    peak_memory_mib: dict[str, float]
    peak_disk_mib: dict[str, float]
    temporal_samples: list[Sample]
    postgres_samples: list[Sample]
    latencies_s: list[float]

    @property
    def jobs_per_s(self) -> float | None:
        return self.completed / self.elapsed_s if self.completed and self.elapsed_s else None


async def _job(client: Client, run_id: str, i: int, progress: Progress, slots: asyncio.Semaphore):
    job_id = f"{run_id}-job-{i}"
    began = time.monotonic()
    progress.started += 1
    progress.in_flight += 1
    progress.max_in_flight = max(progress.max_in_flight, progress.in_flight)
    try:
        result = await client.execute_workflow(
            jobs.Job.run, job_id, id=job_id, task_queue=jobs.WORKFLOW_QUEUE
        )
        if result != job_id:
            raise RuntimeError(f"{job_id} returned {result!r}")
        progress.completed += 1
        progress.completions[job_id] += 1
        progress.latencies_s.append(time.monotonic() - began)
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - a failed job is a terminal state the row counts
        progress.failed += 1
    finally:
        progress.in_flight -= 1
        slots.release()


async def _submit(client: Client, run_id: str, n: int, progress: Progress) -> None:
    slots = asyncio.Semaphore(IN_FLIGHT)
    tasks: set[asyncio.Task] = set()
    try:
        for i in range(n):
            await slots.acquire()
            task = asyncio.create_task(_job(client, run_id, i, progress, slots))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def _start_workers(stack: Stack) -> list[subprocess.Popen]:
    return [
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "dsy_characterize.harness.worker",
                role,
                stack.address,
                NAMESPACE,
            ]
        )
        for role in ("workflow", "activity")
    ]


def _stop_workers(workers: list[subprocess.Popen]) -> None:
    for w in workers:
        w.terminate()
    for w in workers:
        try:
            w.wait(timeout=30)
        except subprocess.TimeoutExpired:
            w.kill()


def _limit_of(temporal: list[Sample], postgres: list[Sample]) -> Limit | None:
    """Stall, timeout and memory signals are read from Temporal's series alone: both series carry
    the same completed and in-flight counts, and Postgres' `max` counter rises as its page cache
    fills. Postgres contributes only a kill or a full disk."""
    found = [
        first_limit("temporal", temporal),
        oom_killed("postgres", postgres),
        disk_full(postgres),
    ]
    return min((f for f in found if f), key=lambda f: f.t, default=None)


async def run_row(
    stack: Stack,
    n_jobs: int,
    *,
    stop_on_limit: bool = True,
    time_cap_s: float | None = None,
    after_limit_s: float = 0.0,
    on_sample=None,
) -> RowResult:
    """Runs `n_jobs` against `stack`. With `stop_on_limit` the run ends at the first limit the
    detector names, `after_limit_s` later (a recording keeps sampling past it); `time_cap_s` ends
    a run that finishes neither way. `on_sample(reading)` sees each sample as it is taken."""
    client = await Client.connect(stack.address, namespace=NAMESPACE)
    progress = Progress()
    workers = _start_workers(stack)
    temporal: list[Sample] = []
    postgres: list[Sample] = []
    peak_mem = {"temporal": 0.0, "postgres": 0.0}
    peak_disk = {"postgres": 0.0}
    limit: Limit | None = None
    limit_seen_at: float | None = None
    await asyncio.sleep(WORKER_START_S)
    began = time.monotonic()
    submit = asyncio.create_task(_submit(client, stack.run_id, n_jobs, progress))
    try:
        while True:
            await asyncio.wait({submit}, timeout=SAMPLE_INTERVAL_S)
            t = time.monotonic() - began
            reading = await asyncio.to_thread(
                stack.read, round(t, 1), progress.completed, progress.in_flight
            )
            temporal.append(reading.temporal)
            postgres.append(reading.postgres)
            peak_mem["temporal"] = max(peak_mem["temporal"], reading.temporal_anon_mib)
            peak_mem["postgres"] = max(peak_mem["postgres"], reading.postgres_anon_mib)
            peak_disk["postgres"] = max(peak_disk["postgres"], reading.postgres_disk_mib)
            if on_sample:
                on_sample(reading)
            limit = limit or _limit_of(temporal, postgres)
            if limit and limit_seen_at is None:
                limit_seen_at = t
            if stop_on_limit and limit_seen_at is not None and t - limit_seen_at >= after_limit_s:
                break
            if submit.done() or (time_cap_s is not None and t >= time_cap_s):
                break
    finally:
        elapsed = time.monotonic() - began
        in_flight_at_end = progress.in_flight
        submit.cancel()
        await asyncio.gather(submit, return_exceptions=True)
        _stop_workers(workers)
    done = progress.completed + progress.failed >= n_jobs
    if limit is None and done:
        result = "completed"
    elif limit is None:
        result = "aborted"
    else:
        result = "stopped" if limit.signal in ("oom_killed", "disk_full") else "stalled"
    return RowResult(
        variant=stack.limits.variant,
        limits=stack.limits,
        jobs=n_jobs,
        result=result,
        started=progress.started,
        completed=progress.completed,
        failed=progress.failed,
        in_flight_at_end=in_flight_at_end,
        max_in_flight=progress.max_in_flight,
        doubled=sum(1 for c in progress.completions.values() if c > 1),
        elapsed_s=elapsed,
        first_limit=limit,
        peak_memory_mib=peak_mem,
        peak_disk_mib=peak_disk,
        temporal_samples=temporal,
        postgres_samples=postgres,
        latencies_s=progress.latencies_s,
    )
