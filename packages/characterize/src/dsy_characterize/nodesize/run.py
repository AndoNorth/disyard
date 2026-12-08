"""One row of the table: the stack, the run, the host's memory beside it and the report.

The host's available memory is read at every sample of the driver, because a row that takes the
host close to its limit is the reason rows run one at a time. A row the host cannot start is a
`not_run` row with its reason, never a missing one.
"""

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..harness.driver import RowResult, run_row
from ..harness.result import to_report
from ..harness.temporal import StackError, _docker, stack
from ..model import Flag, Report, Row
from ..report.layout import RunFolder, data_dir
from .rows import JOBS, RowSpec, chart_keys

# Spike S3b's rows left 1.65 GiB available; under 2 GiB the host is in the pressure the table
# states, and a row that starts under the margin below cannot be told apart from a starved Temporal.
MEMORY_PRESSURE_MIB = 2048
# What a row needs beyond its two containers: the workers and the driver.
HEADROOM_MIB = 1536
# A row that neither completes nor stalls by then ends as `aborted`; spike S3b's rows ran 50 to 55
# minutes.
TIME_CAP_S = 5400.0


def available_mib() -> float:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 1024
    raise RuntimeError("/proc/meminfo has no MemAvailable")


@dataclass
class Outcome:
    spec: RowSpec
    report: Report
    result: RowResult | None
    host_available_mib: list[tuple[float, float]] = field(default_factory=list)
    other_containers: int = 0

    @property
    def min_available_mib(self) -> float | None:
        return min((v for _, v in self.host_available_mib), default=None)


def _report_ids(spec: RowSpec, report: Report) -> Report:
    """The harness names a report for the harness; a table row is named for its row, so each row
    has a report of its own."""
    sha = report.header.git_sha[:8]
    date = report.header.date
    header = report.header.model_copy(
        update={"point": spec.point, "run_id": f"{date}-{report.header.preset}-{spec.point}-{sha}"}
    )
    # The hash covers the container sizes of the row too: the harness hashes the workload alone.
    digest = hashlib.sha256(f"{report.header.scenario.hash}{spec.variant}".encode()).hexdigest()
    scenario = report.header.scenario.model_copy(update={"hash": digest})
    row = report.rows[0].model_copy(update={"variant": spec.variant})
    return report.model_copy(
        update={"header": header.model_copy(update={"scenario": scenario}), "rows": [row]}
    )


def not_run(spec: RowSpec, reason: str, base: Report) -> Report:
    """`base` is any report of this host, whose header the row shares."""
    row = Row(
        variant=spec.variant,
        result="not_run",
        jobs_per_s=None,
        peak_memory_mib=None,
        peak_disk_mib=None,
        first_limit=None,
        reason=reason,
    )
    report = base.model_copy(update={"kind": "baseline", "measurements": [], "rows": [row]})
    return _report_ids(spec, report)


def host_report_base(spec: RowSpec) -> Report:
    """A report of this host with no run behind it, for a row that did not run."""
    empty = RowResult(
        variant=spec.variant,
        limits=spec.limits,
        jobs=JOBS,
        result="aborted",
        started=0,
        completed=0,
        failed=0,
        in_flight_at_end=0,
        max_in_flight=0,
        doubled=0,
        elapsed_s=0.0,
        first_limit=None,
        peak_memory_mib={"temporal": 0.0, "postgres": 0.0},
        peak_disk_mib={"postgres": 0.0},
        temporal_samples=[],
        postgres_samples=[],
        latencies_s=[],
    )
    return to_report(empty)


def need_mib(spec: RowSpec) -> int:
    return spec.limits.temporal_mib + spec.limits.postgres_mib + HEADROOM_MIB


def run(spec: RowSpec, jobs: int = JOBS, time_cap_s: float = TIME_CAP_S) -> Outcome:
    """Runs `spec` once. Raw series go to the data directory, outside the working copy."""
    free = available_mib()
    if free < need_mib(spec):
        reason = (
            f"the host had {free:.0f} MiB available and the row needs {need_mib(spec)} MiB "
            "for its two containers and the workers"
        )
        return Outcome(spec, not_run(spec, reason, host_report_base(spec)), None)
    memory: list[tuple[float, float]] = []
    began = time.monotonic()

    def on_sample(_reading: object) -> None:
        memory.append((round(time.monotonic() - began, 1), round(available_mib(), 1)))

    try:
        with chart_keys(spec), stack(spec.limits) as s:
            others = len(_docker("ps", "-q").split()) - 2
            result = asyncio.run(run_row(s, jobs, time_cap_s=time_cap_s, on_sample=on_sample))
    except StackError as error:
        reason = f"the stack did not start: {error}"
        return Outcome(spec, not_run(spec, reason, host_report_base(spec)), None)
    report = _report_ids(spec, to_report(result, other_containers=others))
    low = min((v for _, v in memory), default=None)
    flags: list[Flag] = list(report.flags)
    if low is not None and low < MEMORY_PRESSURE_MIB:
        flags.append("memory_pressure")
    return Outcome(spec, report.model_copy(update={"flags": flags}), result, memory, others)


def write_raw(outcome: Outcome, data: Path | None = None) -> Path | None:
    """The samples of the run, for a reader who recomputes the row; None for a row that did not
    run."""
    if outcome.result is None:
        return None
    folder = RunFolder(data or data_dir(), outcome.report.header.run_id).create()
    r = outcome.result
    folder.write_json(
        "samples.json",
        {
            "temporal": [s.__dict__ for s in r.temporal_samples],
            "postgres": [s.__dict__ for s in r.postgres_samples],
            "host_available_mib": outcome.host_available_mib,
        },
    )
    return folder.path


def stall_began_at(result: RowResult) -> int | None:
    """Jobs completed when Temporal's `memory.events` `max` first rose: the point from which the
    container fought its limit, usually many minutes before the detector names the stall. None
    when the counter never rose (a stall with no memory cause) or the run named no limit."""
    if result.first_limit is None:
        return None
    return next((s.completed for s in result.temporal_samples if s.memory_max > 0), None)


def problems(spec: RowSpec, result: RowResult | None) -> list[str]:
    """What fails the issue: a row that neither completes nor stalls, or that has a `first_limit`
    and a completed status. A row that did not run is recorded, not failed."""
    if result is None:
        return []
    out = []
    if result.result == "aborted":
        out.append(f"{spec.id} ended at the time cap neither completed nor stalled")
    if result.result == "completed" and result.first_limit:
        out.append(f"{spec.id} is completed and also names a first limit")
    if result.result in ("stalled", "stopped") and not result.first_limit:
        out.append(f"{spec.id} is {result.result} and names no first limit")
    return out


def report_json(report: Report) -> str:
    return json.dumps(report.to_json_data(), indent=2) + "\n"
