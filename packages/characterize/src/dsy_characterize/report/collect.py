"""The collector: the series a measurement names, read for a run's window and summarized.

A series is read through `dsy_obs.query.prom` as a subquery over the window, so the same code
reads a live Prometheus and replays a recorded answer: `Fetch` is the only seam. A load run's
end-to-end times come from the ledger of `dsy-load`, and the memory counters of a container from the
cgroup sampler.
"""

import math
import statistics
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..harness.cgroup import CgroupError, read_events
from ..model import Measurement
from .layout import RunFolder

# The recorded series are `rate(...[2m])`, which under-reads until its window has filled, so the
# first two minutes of a run are not a measurement of the system.
WARMUP_S = 120.0
STEP_S = 30
# The statuses of a `job` observation that end a job, as `dsy-load reconcile` writes them.
TERMINAL = frozenset({"succeeded", "failed", "cancelled", "terminated"})

Fetch = Callable[[str, float, float, int], list[dict]]
Read = Callable[[str], dict[str, int]]


class CollectError(Exception):
    """A series that cannot become a measurement: no sample in the window, or several series."""


@dataclass(frozen=True)
class Window:
    start: float
    end: float
    warmup_s: float = WARMUP_S


@dataclass(frozen=True)
class Series:
    name: str
    unit: str
    query: str


def live_fetch(address: str) -> Fetch:
    """Reads the window of a live Prometheus at `address`: an instant subquery pinned to the end
    of the window with `@`, so the answer does not depend on when the collector runs."""
    from dsy_obs.query import prom

    def fetch(expr: str, start: float, end: float, step_s: int) -> list[dict]:
        span = max(int(end - start), step_s)
        return prom(address, f"({expr})[{span}s:{step_s}s] @ {end:.0f}")

    return fetch


def collect(
    series: Iterable[Series], window: Window, fetch: Fetch, folder: RunFolder | None = None
) -> list[Measurement]:
    """One measurement per series. Each answer is kept in `folder/series/<name>.json` first, so a
    measurement can be recomputed from the raw data after the cluster is gone."""
    measurements = []
    for s in series:
        answer = fetch(s.query, window.start, window.end, STEP_S)
        if folder:
            folder.write_json(
                f"series/{s.name}.json",
                {"query": s.query, "start": window.start, "end": window.end, "result": answer},
            )
        measurements.append(measure_series(s, answer, window))
    return measurements


def measure_series(series: Series, answer: list[dict], window: Window) -> Measurement:
    if len(answer) != 1:
        raise CollectError(
            f"{series.name}: the query returned {len(answer)} series, aggregate it to one: "
            f"{series.query}"
        )
    samples = [(float(t), float(v)) for t, v in answer[0]["values"]]
    in_run = [(t, v) for t, v in samples if window.start <= t <= window.end]
    cutoff = window.start + window.warmup_s
    kept = [v for t, v in in_run if t >= cutoff and math.isfinite(v)]
    if not kept:
        raise CollectError(
            f"{series.name}: no finite sample after the {window.warmup_s:.0f} s warm-up in a "
            f"window of {window.end - window.start:.0f} s"
        )
    return describe(
        series.name,
        series.unit,
        kept,
        warmup_discarded=sum(1 for t, _ in in_run if t < cutoff),
        query=series.query,
    )


def describe(
    name: str, unit: str, values: Sequence[float], *, warmup_discarded: int, query: str
) -> Measurement:
    ordered = sorted(values)
    return Measurement(
        name=name,
        unit=unit,
        n=len(ordered),
        warmup_discarded=warmup_discarded,
        min=ordered[0],
        p50=percentile(ordered, 50),
        p90=percentile(ordered, 90),
        p99=percentile(ordered, 99),
        max=ordered[-1],
        mean=statistics.fmean(ordered),
        # The population deviation, so a single sample has a deviation of 0 and not an error.
        stdev=statistics.pstdev(ordered),
        query=query,
    )


def percentile(ordered: Sequence[float], q: float) -> float:
    """The `q`th percentile of sorted values, interpolated between the two nearest ranks."""
    rank = (len(ordered) - 1) * q / 100
    low = math.floor(rank)
    high = math.ceil(rank)
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def ledger_end_to_end(lines: Iterable[Any]) -> list[float]:
    """Seconds from the acceptance of each job to its terminal status, from the ledger's lines.

    A `job` observation carries the server's `created_at` and `terminal_at` when the reconcile
    read them; otherwise the time the entry was accepted and the time the terminal status was
    first seen stand in, which is accurate to the reconcile's poll."""
    accepted: dict[str, datetime] = {}
    ended: dict[str, Any] = {}
    for line in lines:
        if line.kind == "entry" and line.outcome == "accepted" and line.job_id:
            accepted.setdefault(line.job_id, line.ts)
        elif line.kind == "observation" and line.name == "job" and line.status in TERMINAL:
            ended.setdefault(line.job_id, line)
    times = []
    for job_id, seen in ended.items():
        start = seen.created_at or accepted.get(job_id)
        if start is not None:
            times.append(((seen.terminal_at or seen.ts) - start).total_seconds())
    return times


def end_to_end_measurement(times: Sequence[float]) -> Measurement:
    if not times:
        raise CollectError("the ledger has no job with an acceptance and a terminal status")
    return describe(
        "job_end_to_end_seconds",
        "s",
        times,
        warmup_discarded=0,
        query="ledger:end_to_end_seconds",
    )


class MemorySampler:
    """Samples `memory.events` of the named containers every `interval_s` into
    `memory_events.jsonl`, from `start` until `stop`.

    A container that cannot be read is written as an error line, so a gap in the samples is
    visible in the raw data and is not mistaken for a quiet counter."""

    def __init__(
        self,
        folder: RunFolder,
        containers: Sequence[str],
        interval_s: float = 10.0,
        read: Read = read_events,
        clock: Callable[[], float] | None = None,
    ):
        self._folder = folder
        self._containers = containers
        self._interval_s = interval_s
        self._read = read
        self._clock = clock or time.time
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self) -> "MemorySampler":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stopped.set()
        self._thread.join()

    def __enter__(self) -> "MemorySampler":
        return self.start()

    def __exit__(self, *_: object) -> None:
        self.stop()

    def sample(self) -> None:
        for container in self._containers:
            line: dict[str, Any] = {"t": self._clock(), "container": container}
            try:
                line["events"] = self._read(container)
            except CgroupError as error:
                line["error"] = str(error)
            self._folder.append_line("memory_events.jsonl", line)

    def _loop(self) -> None:
        # One sample on entry and one on exit, so even a short run has a start and an end counter.
        self.sample()
        while not self._stopped.wait(self._interval_s):
            self.sample()
        self.sample()
