"""The whole-platform row: one saturating level 0 load through the dispatch API on the soak
preset's own slots, for 16 hours or 100,000 jobs, whichever ends first.

`run_platform` is the loop and touches the world only through `Ports`, as the soak runner does, and
reuses the soak runner's preflight, slot check, component monitor and 6-hourly export. Nothing here
changes the cluster's preset or its slot counts: a count that moves ends the run as an
infrastructure abort. What the run read is kept as `raw`, from which `measure` and the report are
made again after the cluster is gone.
"""

import json
import os
import re
import statistics
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from ..harness import limit as limit_detector
from ..harness import preflight
from ..model import Measurement
from ..report.collect import describe
from ..soak import export
from ..soak.abort import SoakAbort, check_slots

POINT = "nodesize-platform"
PRESET = "soak"
LOAD_PRESET = "nodesize-platform"
WINDOW_S = 16 * 3600
JOB_CAP = 100_000
TICK_S = 60
# Jobs ended are counted in the application database, and the stores' sizes are read by `du` in
# their pods, so neither runs every tick.
ENDED_EVERY_S = 300
STORES_EVERY_S = 900
QUARTERS = 4
# A difference from the expected jobs beyond this share needs a stated reason in the report.
GAP_EXPLAIN_PCT = 25.0
PROJECTED_JOBS = 100_000
STORES = {
    "appdb": "appdb-0",
    "temporaldb": "temporaldb-0",
    "objectstore": "objectstore-0",
    "rabbitmq": "rabbitmq-0",
}


class Load(Protocol):
    def stop(self) -> None: ...

    def failed(self) -> str | None: ...


@dataclass(frozen=True)
class Finish:
    """What the end of the load left: the jobs cancelled, the reconcile of the ledger and the end
    time of each job it saw ended."""

    cancelled: int
    reconcile: dict
    terminal_at: list[float]


@dataclass
class Ports:
    preflight: Callable[[], preflight.Result]
    read_slots: Callable[[], dict[str, int]]
    start_load: Callable[[], Load]
    monitor: Callable[[], Mapping[str, limit_detector.Sample]]
    # (one-minute load average, logical CPUs) of the host.
    host_load: Callable[[], tuple[float, int]]
    # Working-set MiB of each pod of the platform and its stores.
    memory_by_pod: Callable[[], dict[str, float]]
    # Jobs ended since the wall-clock second given.
    ended: Callable[[float], int]
    store_sizes: Callable[[], dict[str, float]]
    source: export.EvidenceSource
    finish: Callable[[bool], Finish]
    annotate: Callable[[str], None]
    abort_requested: Callable[[], bool] = lambda: False
    now: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    wall: Callable[[], float] = time.time


class Refused(Exception):
    """The run did not start: the preflight failed or the slots are not what the row measures."""


def workload(pod: str) -> str:
    """The long-lived component a pod belongs to, from the pod's name."""
    return export.workload(pod)


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def quarter_rates(
    terminal_at: Sequence[float], start: float, end: float, quarters: int = QUARTERS
) -> list[float]:
    """Jobs ended per second in each equal part of `start` to `end`. A job that ended at `end` falls
    in the last part."""
    if end <= start:
        raise ValueError("the window has no length")
    width = (end - start) / quarters
    counts = [0] * quarters
    for t in terminal_at:
        if start <= t <= end:
            counts[min(int((t - start) // width), quarters - 1)] += 1
    return [c / width for c in counts]


def quarter_host(
    samples: Sequence[Mapping[str, Any]], elapsed_s: float, quarters: int = QUARTERS
) -> list[dict[str, float | None]]:
    """The mean load per logical CPU and the mean available memory of the host over each quarter of
    the run, from the samples whose `t_s` falls in it; None for a quarter with no sample."""
    width = elapsed_s / quarters
    out: list[dict[str, float | None]] = []
    for q in range(quarters):
        inside = [
            s
            for s in samples
            if q * width <= s["t_s"] < (q + 1) * width
            or (q == quarters - 1 and s["t_s"] == elapsed_s)
        ]
        loads = [s["load1"] / s["cores"] for s in inside if s.get("load1") is not None]
        free = [s["available_mib"] for s in inside if s.get("available_mib") is not None]
        out.append(
            {
                "load_per_cpu": statistics.fmean(loads) if loads else None,
                "available_mib": statistics.fmean(free) if free else None,
            }
        )
    return out


def drift_pct(rates: Sequence[float]) -> float | None:
    """The last quarter's rate against the first's, in percent; None when the first is 0."""
    return (rates[-1] - rates[0]) / rates[0] * 100 if rates and rates[0] else None


def growth_per_10k(points: Sequence[tuple[float, float]]) -> tuple[float, float] | None:
    """`(MiB per 10,000 jobs, projected MiB at 100,000 jobs)` of a store from `(jobs ended, MiB)`
    readings, by least squares over them; None when the jobs did not change between readings. The
    projection continues the fitted line from the last reading, so it is an estimate."""
    if len(points) < 2:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    mean_x, mean_y = statistics.fmean(xs), statistics.fmean(ys)
    spread = sum((x - mean_x) ** 2 for x in xs)
    if spread == 0:
        return None
    slope = sum((x - mean_x) * (y - mean_y) for x, y in points) / spread
    return slope * 10_000, ys[-1] + slope * (PROJECTED_JOBS - xs[-1])


def gap_pct(completed: int, expected: float) -> float:
    """Jobs completed against the jobs the two-slot rate predicts for the window, in percent."""
    return (completed - expected) / expected * 100


def two_slot_rate(folder: Path) -> tuple[float, str]:
    """The two-slot level 0 saturation of the newest soak throughput report of `folder`, and the
    name of the report it came from."""
    reports = sorted(folder.glob("*-soak-throughput-*.json"))
    if not reports:
        raise FileNotFoundError(f"no soak throughput report in {folder}")
    newest = reports[-1]
    for m in json.loads(newest.read_text())["measurements"]:
        if m["name"] == "s2_l0_saturation_jobs_per_s":
            return m["p50"], newest.name
    raise KeyError(f"{newest.name} has no s2_l0_saturation_jobs_per_s")


def load_sample() -> tuple[float, int]:
    return os.getloadavg()[0], os.cpu_count() or 1


class _Loop:
    def __init__(self, ports: Ports, folder: Path, git_sha: str):
        self.ports, self.folder, self.git_sha = ports, folder, git_sha
        self.began = ports.now()
        self.began_wall = ports.wall()
        self.samples: list[dict] = []
        self.memory: dict[str, list[float]] = {}
        self.stores: dict[str, list[tuple[float, float]]] = {}
        self.ended = 0
        self.last_ended = self.last_stores = float("-inf")
        self.series: dict[str, list[limit_detector.Sample]] = {}
        self.limit: limit_detector.Limit | None = None
        self.notes: list[str] = []
        self.exports = export.schedule(WINDOW_S)[:-1]
        self.exporter = ThreadPoolExecutor(max_workers=1, thread_name_prefix="platform-export")
        self.exported: list[tuple[float, Future]] = []

    def elapsed(self) -> float:
        return self.ports.now() - self.began

    def read(self, what: str, reader: Callable[[], Any], default: Any) -> Any:
        """A reading that failed is a note and a gap in the series, never an end of a run of hours:
        the monitor, not this, decides when the host can no longer carry it."""
        try:
            return reader()
        except Exception as error:
            self.notes.append(f"{what} at {self.elapsed():.0f} s: {type(error).__name__}: {error}")
            return default

    def tick(self, slots: dict[str, int], load: Load) -> None:
        if self.ports.abort_requested():
            raise SoakAbort(["the operator asked for an abort"])
        check_slots(slots, self.ports.read_slots())
        t = self.elapsed()
        monitored = self.ports.monitor()
        for component, sample in monitored.items():
            samples = self.series.setdefault(component, [])
            samples.append(sample)
            found = limit_detector.first_limit(component, samples)
            if found and self.limit is None:
                self.limit = found
                self.ports.annotate(f"limit: {found.component} {found.signal}")
        load1, cores = self.read("host load", self.ports.host_load, (None, 1))
        available = self.read_available()
        self.samples.append(
            {"t_s": round(t, 1), "load1": load1, "cores": cores, "available_mib": available}
        )
        by_pod = self.read("pod memory", self.ports.memory_by_pod, {})
        totals: dict[str, float] = {}
        for pod, mib in by_pod.items():
            totals[workload(pod)] = totals.get(workload(pod), 0.0) + mib
        for name, mib in totals.items():
            self.memory.setdefault(name, []).append(mib)
        if t - self.last_ended >= ENDED_EVERY_S:
            self.last_ended = t
            self.ended = self.read(
                "jobs ended", lambda: self.ports.ended(self.began_wall), self.ended
            )
        if t - self.last_stores >= STORES_EVERY_S:
            self.last_stores = t
            for name, mib in self.read("store sizes", self.ports.store_sizes, {}).items():
                self.stores.setdefault(name, []).append((self.ended, mib))
        failure = load.failed()
        if failure and failure not in self.notes:
            self.notes.append(failure)
            raise SoakAbort([failure])
        while self.exports and t >= self.exports[0]:
            self.exports.pop(0)
            record = self.record(final=False)
            future = self.exporter.submit(self.ports.source.collect, record)
            self.exported.append((record.upto_s, future))

    def read_available(self) -> float | None:
        try:
            from ..report.flags import read_available_mib

            return read_available_mib()
        except (OSError, ValueError):
            return None

    def record(self, final: bool) -> export.RunRecord:
        from ..soak import timetable

        upto = self.elapsed()
        return export.RunRecord(
            run_name=self.folder.name,
            started=self.began_wall,
            upto_s=upto,
            length_s=WINDOW_S,
            rehearsal=True,
            git_sha=self.git_sha,
            timetable=timetable.Timetable(WINDOW_S, True, None, ()).as_document(),
            ledgers=[export.ledger_id(self.folder.name, LOAD_PRESET)],
            notes=list(self.notes),
            final=final,
        )


def run_platform(ports: Ports, folder: Path, git_sha: str) -> dict:
    """Runs the row once and returns `raw`. Raises `Refused` before it loads anything."""
    pre = ports.preflight()
    if pre.failures:
        raise Refused("preflight failed: " + "; ".join(f"{f.id}: {f.detail}" for f in pre.failures))
    slots = ports.read_slots()
    if slots.get("simulate-worker", 0) < 1:
        raise Refused(f"the cluster has no simulate slot: {slots}")
    loop = _Loop(ports, folder, git_sha)
    load = ports.start_load()
    ports.annotate(f"nodesize-platform: start, slots {slots}")
    ended_by, abort = "window", []
    try:
        loop.tick(slots, load)
        while True:
            if loop.limit is not None:
                ended_by = "limit"
                break
            if loop.ended >= JOB_CAP:
                ended_by = "job_cap"
                break
            left = WINDOW_S - loop.elapsed()
            if left <= 0:
                break
            ports.sleep(min(TICK_S, left))
            loop.tick(slots, load)
    except SoakAbort as stop:
        ended_by, abort = "abort", stop.evidence
        ports.annotate(f"nodesize-platform: abort, {'; '.join(abort)}")
    finally:
        load.stop()
    elapsed = loop.elapsed()
    ports.annotate(f"nodesize-platform: end, {ended_by}")
    loop.exporter.shutdown(wait=True)
    for upto, future in loop.exported:
        if (error := future.exception()) is not None:
            loop.notes.append(f"export at {upto:g} s failed: {error}")
    finish = ports.finish(ended_by != "abort")
    loop.read("final export", lambda: ports.source.collect(loop.record(final=True)), None)
    return {
        "git_sha": git_sha,
        "window": {
            "start": loop.began_wall,
            "planned_s": WINDOW_S,
            "elapsed_s": elapsed,
            "ended_by": ended_by,
            "job_cap": JOB_CAP,
        },
        "load_preset": LOAD_PRESET,
        "slots": slots,
        "abort": abort,
        "first_limit": (
            {"component": loop.limit.component, "signal": loop.limit.signal, "t_s": loop.limit.t}
            if loop.limit
            else None
        ),
        "cancelled": finish.cancelled,
        "reconcile": finish.reconcile,
        "terminal_at": finish.terminal_at,
        "samples": loop.samples,
        "memory_mib": loop.memory,
        "stores_mib": {name: [list(p) for p in pts] for name, pts in loop.stores.items()},
        "notes": loop.notes,
    }


def completed(raw: Mapping) -> int:
    return raw["reconcile"]["counts"]["completed"]


def measure(raw: Mapping) -> list[Measurement]:
    """The measurements of a run, the jobs per second first: the point's primary figure."""
    window = raw["window"]
    elapsed = window["elapsed_s"]
    done = completed(raw)
    query = (
        "jobs the ledger's reconcile counts completed over the seconds from the start of the load "
        "to the end of the window"
    )
    out = [
        describe("jobs_per_s", "jobs/s", [done / elapsed], warmup_discarded=0, query=query),
        describe("jobs_completed", "jobs", [float(done)], warmup_discarded=0, query=query),
    ]
    terminal = raw["terminal_at"]
    start = window["start"]
    rates = quarter_rates(terminal, start, start + elapsed)
    host = quarter_host(raw["samples"], elapsed)
    for q, (rate, h) in enumerate(zip(rates, host, strict=True), start=1):
        out.append(
            describe(
                f"quarter_{q}_jobs_per_s",
                "jobs/s",
                [rate],
                warmup_discarded=0,
                query=f"jobs that ended in quarter {q} of the window per second, from the ledger",
            )
        )
        for key, unit in (("load_per_cpu", "load per CPU"), ("available_mib", "MiB")):
            if h[key] is not None:
                out.append(
                    describe(
                        f"quarter_{q}_host_{key}",
                        unit,
                        [h[key]],
                        warmup_discarded=0,
                        query=f"mean of the host samples of quarter {q}, one a minute",
                    )
                )
    drift = drift_pct(rates)
    if drift is not None:
        out.append(
            describe(
                "last_vs_first_quarter_pct",
                "%",
                [drift],
                warmup_discarded=0,
                query="last quarter's jobs per second against the first quarter's",
            )
        )
    for component, values in sorted(raw["memory_mib"].items()):
        out.append(
            describe(
                f"memory_mib_{_slug(component)}",
                "MiB",
                values,
                warmup_discarded=0,
                query=f"working set of the pods of {component}, one a minute; max is the peak",
            )
        )
    for store, points in sorted(raw["stores_mib"].items()):
        out.append(
            describe(
                f"disk_mib_{_slug(store)}",
                "MiB",
                [p[1] for p in points],
                warmup_discarded=0,
                query=f"`du` of the volume of {store}, every 15 minutes; max is the peak",
            )
        )
        grown = growth_per_10k([(p[0], p[1]) for p in points])
        if grown:
            per_10k, projected = grown
            out.append(
                describe(
                    f"growth_mib_per_10k_jobs_{_slug(store)}",
                    "MiB (estimate)",
                    [per_10k],
                    warmup_discarded=0,
                    query=f"least-squares slope of {store}'s size against jobs ended, times 10,000",
                )
            )
            out.append(
                describe(
                    f"projected_mib_at_100k_jobs_{_slug(store)}",
                    "MiB (estimate)",
                    [projected],
                    warmup_discarded=0,
                    query=f"{store}'s last size plus the slope times the jobs left to 100,000",
                )
            )
    return out


@dataclass
class Account:
    """What the report says of a run that the measurements do not: how it ended and how its jobs
    fared."""

    ended_by: str
    completed: int
    stopped_expected: int
    non_clean: dict[str, int] = field(default_factory=dict)


def account(raw: Mapping) -> Account:
    counts = raw["reconcile"]["counts"]
    bad = {
        k: counts[k] for k in ("lost", "duplicated", "unknown", "unexpected", "stuck") if counts[k]
    }
    return Account(raw["window"]["ended_by"], counts["completed"], counts["stopped_expected"], bad)
