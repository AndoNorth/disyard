"""A row of the harness as a report of contracts/baseline, as `dsy_characterize.model` types it."""

import hashlib
import json
import math
import os
import platform
import subprocess
import time
from pathlib import Path

from ..model import (
    Allocatable,
    Config,
    FirstLimit,
    Header,
    Host,
    Invariants,
    Load,
    Measurement,
    QuietCheck,
    Repeats,
    Report,
    Row,
    ScenarioRef,
)
from . import jobs
from .driver import IN_FLIGHT, RowResult
from .temporal import ROOT

POINT = "nodesize-temporal"
# The first completed jobs include the workers' warm-up.
WARMUP_JOBS = 50
SEED = 1


def _git_sha() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def _cpu_model() -> str:
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        if line.startswith("model name"):
            return line.split(":", 1)[1].strip()
    return platform.processor() or "unknown"


def _ram_mib() -> int:
    kib = next(
        int(line.split()[1])
        for line in Path("/proc/meminfo").read_text().splitlines()
        if line.startswith("MemTotal")
    )
    return kib // 1024


def _percentile(sorted_values: list[float], q: float) -> float:
    return sorted_values[min(len(sorted_values) - 1, math.ceil(q * len(sorted_values)) - 1)]


def latency_measurement(latencies_s: list[float]) -> list[Measurement]:
    """End-to-end seconds of the jobs after the warm-up, or none when too few completed."""
    kept = sorted(latencies_s[WARMUP_JOBS:])
    if not kept:
        return []
    mean = sum(kept) / len(kept)
    stdev = math.sqrt(sum((v - mean) ** 2 for v in kept) / len(kept))
    return [
        Measurement(
            name="end_to_end_s",
            unit="s",
            n=len(kept),
            warmup_discarded=WARMUP_JOBS,
            min=kept[0],
            p50=_percentile(kept, 0.5),
            p90=_percentile(kept, 0.9),
            p99=_percentile(kept, 0.99),
            max=kept[-1],
            mean=mean,
            stdev=stdev,
            query="ledger:end_to_end",
        )
    ]


def to_report(result: RowResult, preset: str = "harness", other_containers: int = 0) -> Report:
    """The report of one row. The product's heartbeat and checkpoint settings do not exist in the
    harness, so those two fields carry the activity timeout, the only timer a job has."""
    cores = os.cpu_count() or 1
    ram = _ram_mib()
    wsl = "microsoft" in platform.release().lower()
    lost = result.started - result.completed - result.failed - result.in_flight_at_end
    scenario = json.dumps(
        {
            "tasks": jobs.TASKS,
            "work_s": jobs.WORK_S,
            "event_bytes": jobs.EVENT_BYTES,
            "in_flight": IN_FLIGHT,
            "jobs": result.jobs,
        },
        sort_keys=True,
    )
    findings = (
        [f"{other_containers} containers of other work ran on the daemon"]
        if other_containers
        else []
    )
    row = Row(
        variant=result.variant,
        result=result.result,
        jobs_per_s=round(result.jobs_per_s, 2) if result.jobs_per_s else None,
        peak_memory_mib=round(result.peak_memory_mib["temporal"], 1),
        peak_disk_mib=round(result.peak_disk_mib["postgres"], 1),
        first_limit=FirstLimit(
            component=result.first_limit.component, signal=result.first_limit.signal
        )
        if result.first_limit
        else None,
        reason="the run reached the time cap" if result.result == "aborted" else None,
    )
    invariants = Invariants(
        no_job_lost=lost == 0,
        no_job_doubled=result.doubled == 0,
        caps_hold=result.max_in_flight <= IN_FLIGHT,
    )
    broken = not all(invariants.model_dump().values())
    return Report(
        kind="failure" if broken else "baseline",
        header=Header(
            run_id=f"{time.strftime('%Y-%m-%d')}-{preset}-{_git_sha()[:8]}-harness",
            date=time.strftime("%Y-%m-%d"),
            point=POINT,
            git_sha=_git_sha(),
            versions_hash=hashlib.sha256((ROOT / "deploy/versions.yaml").read_bytes()).hexdigest(),
            preset=preset,
            preset_hash=None,
            nodes=[],
            load=Load(
                mode="fixed",
                profile=f"in-flight-{IN_FLIGHT}",
                hash=hashlib.sha256(scenario.encode()).hexdigest(),
            ),
            host=Host(
                cpu_model=_cpu_model(),
                cores=cores,
                ram_mib=ram,
                kernel=platform.release(),
                wsl=wsl,
            ),
            host_class=f"{'wsl' if wsl else 'linux'}-{cores}c-{round(ram / 1024)}g",
            allocatable=Allocatable(cpu_millis=cores * 1000, memory_mib=ram),
            config=Config(
                slots={"workflow": 1, "activity": 1},
                caps={"in_flight": IN_FLIGHT},
                quotas={"jobs": result.jobs},
                heartbeat_s=jobs.ACTIVITY_TIMEOUT.total_seconds(),
                checkpoint_interval_s=jobs.ACTIVITY_TIMEOUT.total_seconds(),
            ),
            scenario=ScenarioRef(hash=hashlib.sha256(scenario.encode()).hexdigest(), seeds=[SEED]),
            cache_state="cold",
            quiet_check=QuietCheck(passed=not findings, findings=findings),
            rehearsal=False,
        ),
        measurements=latency_measurement(result.latencies_s),
        repeats=Repeats(runs=1, median_run=1, spread_pct=0, noisy=False),
        flags=["single_run"] + (["shared_daemon"] if other_containers else []),
        comparison=None,
        rows=[row],
        invariants=invariants,
    )


def summary(result: RowResult) -> str:
    rate = f"{result.jobs_per_s:.1f}" if result.jobs_per_s else "none"
    limit = (
        f"{result.first_limit.component} {result.first_limit.signal} "
        f"at {result.first_limit.t:.0f} s"
        if result.first_limit
        else "none"
    )
    return (
        f"{result.variant}: {result.result}, {result.completed} of {result.jobs} jobs "
        f"({result.failed} failed) in {result.elapsed_s:.0f} s, {rate} jobs/s, "
        f"peak anon temporal {result.peak_memory_mib['temporal']:.0f} MiB "
        f"postgres {result.peak_memory_mib['postgres']:.0f} MiB, "
        f"postgres disk {result.peak_disk_mib['postgres']:.0f} MiB, first limit {limit}"
    )
