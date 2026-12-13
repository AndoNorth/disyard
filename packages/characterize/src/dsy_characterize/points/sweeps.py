"""The throughput and latency sweeps: what a run does on the cluster (`sweep_*`, over a `Live`) and
what it turns the raw readings into (`measure_*`, pure).

A step is one derived scenario of a `characterize-*.yaml` preset run to the end of its jobs. The
raw data of a run keeps, for every step, its window, the ledger's times and the Prometheus answers,
so the measurements are made again from it after the cluster is gone."""

import json
import math
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from dsy_loadgen import matrix
from dsy_loadgen.models import Point, Scenario
from dsy_loadgen.scenario import parse, read

from ..model import Measurement
from ..registry import Context
from ..report.collect import CollectError, Series, Window, describe, measure_series
from .live import SIMULATE, Live, StepFailed, scale_and_wait
from .measure import (
    StepRate,
    achieved_rate,
    completion_rates,
    histogram_measurement,
    saturation,
    scalar,
)

# Longer than the scrape interval, so the last completions of a step are in Prometheus when read.
SCRAPE_SETTLE_S = 30
WARM_JOBS = 8
WARM_RATE = 4.0
WARM_TRIES = 5
PRESETS = Path(__file__).resolve().parents[4] / "loadgen/src/dsy_loadgen/presets"
SLOT_COUNTS = (2, 1)
# A slot count that is not in MEASURED_SLOTS is shown Ready and not loaded, as a `not_run` row.
MEASURED_SLOTS = (2, 1)
UNLOADED = "Ready at rest, not loaded"
LEVELS = ("characterize-throughput-level0", "characterize-throughput-level1")
LATENCY = "characterize-latency"
FIT_FILE = "slot_fit.json"
HALF_SECONDS = 180.0
HALF_MIN_JOBS = 30
POOLS = ("compile", "simulate", "aggregate")


def load_points(preset: str, presets: Path = PRESETS) -> tuple[Scenario, list[Point]]:
    scenario, findings = parse(read(presets / f"{preset}.yaml"))
    if scenario is None or any(not f.warning for f in findings):
        raise StepFailed(f"{preset}: {[f.line() for f in findings]}")
    return scenario, scenario.points


def tag(rate: float) -> str:
    return f"{rate:g}".replace(".", "_")


def range_series(key: str) -> list[Series]:
    def pool(name: str) -> str:
        return f'pod=~"{name}-worker-.*",container!=""'

    # The CPU rate window is 2m: a 1m window holds fewer than two cAdvisor samples at times, and
    # `rate` then answers nothing, which dropped the aggregate pod from a reading.
    series = [
        Series(
            f"{key}_backlog_age_s",
            "s",
            'max(approximate_backlog_age_seconds{task_type="Activity",taskqueue=~"simulate.*"})',
        )
    ]
    for name in ("simulate", "compile", "aggregate"):
        series.append(
            Series(
                f"{key}_{name}_cpu_cores",
                "cores",
                f"sum(rate(container_cpu_usage_seconds_total{{{pool(name)}}}[2m]))",
            )
        )
        series.append(
            Series(
                f"{key}_{name}_memory_mib",
                "MiB",
                f"sum(container_memory_working_set_bytes{{{pool(name)}}})/1048576",
            )
        )
    # Every container of the cluster, then the root cgroup of every node, which adds what the
    # containers do not carry: the kernel, kubelet and the container runtime.
    for name, selector in (
        ("cluster_pods", 'container!=""'),
        ("cluster_nodes", 'id="/"'),
    ):
        series.append(
            Series(
                f"{key}_{name}_cpu_cores",
                "cores",
                f"sum(rate(container_cpu_usage_seconds_total{{{selector}}}[2m]))",
            )
        )
        series.append(
            Series(
                f"{key}_{name}_memory_mib",
                "MiB",
                f"sum(container_memory_working_set_bytes{{{selector}}})/1048576",
            )
        )
    return series


def histogram(live: Live, metric: str, start: float, end: float, extra: str = "") -> dict:
    """The gain of a histogram's buckets and sum between `start` and `end`, by `le` and, for a
    metric that has one, `pool`. A series first observed inside the window has no value at `start`
    and counts from zero: `increase` returns nothing for it, which dropped the metric from the
    first repeat on a fresh cluster."""
    selector = f"{{{extra}}}" if extra else ""
    out: dict[str, Any] = {}
    for part in ("bucket", "sum"):
        by = "le,pool" if "task_seconds" in metric and part == "bucket" else "le"
        by = "pool" if "task_seconds" in metric and part == "sum" else by
        at_end = f"sum by ({by})({metric}_{part}{selector} @ {end:.0f})"
        at_start = f"sum by ({by})({metric}_{part}{selector} @ {start:.0f})"
        expr = f"({at_end} - {at_start}) or {at_end}"
        out[part] = {"query": expr, "answer": live.instant(expr)}
    return out


def step_raw(
    live: Live,
    fetch: Callable[[str, float, float, int], list[dict]],
    scenario: Scenario,
    run_id: str,
    key: str,
    histograms: bool,
) -> dict:
    start = live.now()
    run = live.run_step(scenario, run_id)
    end = live.now()
    series: dict[str, Any] = {}
    for s in range_series(key):
        try:
            series[s.name] = {
                "unit": s.unit,
                "query": s.query,
                "answer": fetch(s.query, start, end, 15),
            }
        except Exception as error:
            series[s.name] = {"unit": s.unit, "query": s.query, "error": str(error)}
    raw = {
        "key": key,
        "rate_per_s": scenario.arrival.rate_per_s if scenario.arrival.kind == "steady" else None,
        "jobs": scenario.jobs,
        "window": [start, end],
        "ledger": asdict(run),
        "series": series,
    }
    if histograms:
        live.sleep(SCRAPE_SETTLE_S)
        end = live.now()
        raw["histograms"] = {
            "admission_wait": histogram(live, "dsy_admission_wait_seconds", start, end),
            "placement_place": histogram(live, "dsy_placement_place_seconds", start, end),
            "task_run": histogram(live, "dsy_worker_task_seconds", start, end, 'exit_class="ok"'),
        }
    return raw


def slot_fit(live: Live, requested: int, pods: list) -> dict:
    """What the revisit of the replica count turns on: the pods that came up, where, and the facts
    that decide whether a second one fits."""
    facts = live.deployment_facts(SIMULATE)
    return {
        "requested": requested,
        "ready": sum(1 for p in pods if p.ready),
        "pods": [asdict(p) for p in pods],
        "deployment": facts,
        "nodes": live.node_facts(),
    }


def fit_line(fit: dict) -> str:
    nodes = sorted(p["node"] or "unscheduled" for p in fit["pods"])
    verdict = "fits" if fit["ready"] == fit["requested"] else "does not fit"
    line = (
        f"simulate scaled to {fit['requested']}: {fit['ready']} Ready on {', '.join(nodes)}, "
        f"{verdict}; requests {fit['deployment']['requests']}, "
        f"affinity {'set' if fit['deployment']['affinity'] else 'none'}, "
        f"node selector {fit['deployment']['node_selector']}"
    )
    waiting = [p["reason"] for p in fit["pods"] if p["reason"]]
    return line + (f"; pending: {waiting[0]}" if waiting else "")


def warm_up(live: Live, scenario: Scenario, point: Point, run_id: str) -> None:
    """Bursts that give every pod of the pool the level's compiled component before a step is
    measured. A pod's first task compiles the component in the pod's own memory: 80 s on the 250m
    slot, and it was killed at an earlier 410Mi limit, which leaves nothing cached for the next
    attempt. Bursts repeat until one has no failed job; each failure is a note, not an error."""
    burst = point.model_copy(update={"rate_per_s": WARM_RATE, "jobs": WARM_JOBS})
    for attempt in range(1, WARM_TRIES + 1):
        try:
            live.run_step(matrix.derive(scenario, burst), f"{run_id}{attempt}")
            return
        except StepFailed as error:
            live.notes.append(f"warm-up {run_id}{attempt}: {error}")
    raise StepFailed(f"no clean warm-up burst in {WARM_TRIES} tries: {live.notes[-1]}")


def sweep_throughput(
    ctx: Context,
    live: Live,
    fetch: Callable[[str, float, float, int], list[dict]],
    presets: Path = PRESETS,
    announce: Callable[[str], None] = print,
) -> dict:
    """Each slot count of the simulate pool in turn, two first so the fit of the second pod is
    shown before anything else, then the ladder of rates of each level at the measured slot counts,
    then the pool back at one slot."""
    (ctx.data_dir / "expected_replicas.json").write_text(json.dumps({SIMULATE: 1}))
    steps, fits, not_run = [], [], []
    stamp = ctx.data_dir.name.removeprefix("throughput-")
    try:
        for slots in SLOT_COUNTS:
            pods = scale_and_wait(live, SIMULATE, slots)
            fit = slot_fit(live, slots, pods)
            fits.append(fit)
            announce(fit_line(fit))
            (ctx.data_dir / FIT_FILE).write_text(json.dumps(fits, indent=1))
            if fit["ready"] != slots or len(pods) != slots:
                not_run.append({"slots": slots, "reason": fit_line(fit)})
                continue
            if slots not in MEASURED_SLOTS:
                not_run.append({"slots": slots, "reason": f"{fit_line(fit)}; {UNLOADED}"})
                continue
            for level, preset in enumerate(LEVELS):
                scenario, points = load_points(preset, presets)
                warm_up(live, scenario, points[0], f"thr-{stamp}-s{slots}-l{level}-warm")
                for point in points:
                    derived = matrix.derive(scenario, point)
                    key = f"s{slots}_l{level}_r{tag(point.rate_per_s)}"
                    steps.append(
                        step_raw(live, fetch, derived, f"thr-{stamp}-{key}", key, histograms=False)
                        | {"slots": slots, "level": level}
                    )
    finally:
        scale_and_wait(live, SIMULATE, 1)
    return {"steps": steps, "fits": fits, "not_run": not_run, "pools": {"compile": 1}}


def sweep_latency(
    ctx: Context,
    live: Live,
    fetch: Callable[[str, float, float, int], list[dict]],
    presets: Path = PRESETS,
) -> dict:
    """The idle floor, the saturation point and half of the capacity the saturation step measured,
    each as one step with its histograms read."""
    scenario, points = load_points(LATENCY, presets)
    stamp = ctx.data_dir.name.removeprefix("latency-")
    steps = []
    capacity = 0.0
    for point in points:
        if point.name == "half":
            half_rate = capacity / 2
            point = point.model_copy(
                update={
                    "rate_per_s": half_rate,
                    "jobs": max(HALF_MIN_JOBS, math.ceil(half_rate * HALF_SECONDS)),
                }
            )
        step = step_raw(
            live,
            fetch,
            matrix.derive(scenario, point),
            f"lat-{stamp}-{point.name}",
            point.name,
            True,
        )
        steps.append(step | {"load": point.name})
        if point.name == "saturation":
            ledger = step["ledger"]
            capacity = achieved_rate(ledger["accepted_at"], ledger["terminal_at"])
            if capacity <= 0:
                raise StepFailed("the saturation step completed no job, so half of it is not known")
    return {"steps": steps, "capacity_jobs_per_s": capacity}


def _series_measurements(step: dict, window: Window) -> tuple[list[Measurement], list[str]]:
    out, missing = [], []
    for name, entry in step["series"].items():
        if "error" in entry:
            missing.append(f"{name}: {entry['error']}")
            continue
        try:
            out.append(
                measure_series(Series(name, entry["unit"], entry["query"]), entry["answer"], window)
            )
        except CollectError as error:
            missing.append(str(error))
    return out, missing


def _histogram_measurement(name: str, unit: str, entry: dict, pool: str | None = None):
    def keep(item: dict) -> bool:
        return pool is None or item["metric"].get("pool") == pool

    buckets = [
        (float(i["metric"]["le"]), float(i["value"][1]))
        for i in entry["bucket"]["answer"]
        if keep(i)
    ]
    total = [float(i["value"][1]) for i in entry["sum"]["answer"] if keep(i)]
    if not buckets:
        return None
    return histogram_measurement(name, "s", buckets, sum(total), entry["bucket"]["query"])


def measure_throughput(raw: dict) -> list[Measurement]:
    saturations: list[Measurement] = []
    per_step: list[Measurement] = []
    for slots in sorted({s["slots"] for s in raw["steps"]}):
        for level in sorted({s["level"] for s in raw["steps"] if s["slots"] == slots}):
            group = [s for s in raw["steps"] if s["slots"] == slots and s["level"] == level]
            rates = []
            for step in group:
                ledger = step["ledger"]
                achieved = achieved_rate(ledger["accepted_at"], ledger["terminal_at"])
                rates.append(StepRate(step["rate_per_s"], achieved))
                per_step.append(
                    scalar(
                        f"{step['key']}_achieved_jobs_per_s",
                        "jobs/s",
                        achieved,
                        "ledger: jobs ended per second from the first acceptance to the last end",
                    )
                )
                buckets = completion_rates(ledger["terminal_at"])
                if buckets:
                    per_step.append(
                        describe(
                            f"{step['key']}_completions_per_s",
                            "jobs/s",
                            buckets,
                            warmup_discarded=0,
                            query="ledger: job ends in 10 s buckets",
                        )
                    )
                series, _ = _series_measurements(step, Window(*step["window"], warmup_s=0))
                per_step.extend(series)
            found = saturation(rates)
            top = found or max(rates, key=lambda r: r.achieved_per_s)
            prefix = f"s{slots}_l{level}"
            saturations.append(
                scalar(
                    f"{prefix}_saturation_jobs_per_s",
                    "jobs/s",
                    top.achieved_per_s,
                    f"ledger: achieved rate at the first rate that rose under 5 percent"
                    f"{'' if found else ' (not reached, the highest achieved rate)'}",
                )
            )
            saturations.append(
                scalar(
                    f"{prefix}_saturation_offered_per_s",
                    "jobs/s",
                    top.rate_per_s,
                    "scenario: the offered rate of the saturation step",
                )
            )
            if top.achieved_per_s > 0:
                saturations.append(
                    scalar(
                        f"{prefix}_saturation_seconds_per_job",
                        "s",
                        1 / top.achieved_per_s,
                        "ledger: the inverse of the saturation rate, to set beside burst-2k's 1.12",
                    )
                )
    return saturations + per_step


def measure_latency(raw: dict) -> list[Measurement]:
    out: list[Measurement] = []
    for step in raw["steps"]:
        load = step["load"]
        ledger = step["ledger"]
        if ledger["end_to_end_s"]:
            out.append(
                describe(
                    f"{load}_job_end_to_end_s",
                    "s",
                    ledger["end_to_end_s"],
                    warmup_discarded=0,
                    query="ledger: acceptance to terminal status of each job",
                )
            )
        hists = step["histograms"]
        found = [
            _histogram_measurement(f"{load}_admission_wait_s", "s", hists["admission_wait"]),
            _histogram_measurement(f"{load}_placement_place_s", "s", hists["placement_place"]),
            *[
                _histogram_measurement(f"{load}_task_run_s_{pool}", "s", hists["task_run"], pool)
                for pool in POOLS
            ],
        ]
        out.extend(m for m in found if m is not None)
        if load == "saturation":
            out.append(
                scalar(
                    "saturation_capacity_jobs_per_s",
                    "jobs/s",
                    achieved_rate(ledger["accepted_at"], ledger["terminal_at"]),
                    "ledger: jobs ended per second in the saturation step",
                )
            )
    return out
