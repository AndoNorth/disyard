"""The compile point: what one build of the workload component costs, and how many builds a batch
of jobs over one shared bundle starts.

A batch is one call of 100 jobs over a bundle that carries a name of this run, so its compile key
has never been built: the first batch is cold. The second batch over the same bundle is warm, so
its builds are the cache's. The compile pool exports no `dsy_worker_task_seconds` series and
`dsy_state_cache_misses` is an unlabelled gauge, so the builds of a batch are the compile cache
entries it added. `compile_claim` holds one row for each key a compile claimed, which says how many
distinct keys the batch built and not how many times one key was built, so no source counts builds
per key.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from dsy_loadgen import shapes
from dsy_loadgen.scenario import parse, read

from ..model import Invariants, Measurement
from ..registry import Context
from ..report.collect import Window
from . import publish
from .db import Sql, count, psql
from .live import COMPILE, Live, StepFailed
from .measure import achieved_rate, scalar
from .sweeps import PRESETS, _histogram_measurement, _series_measurements, histogram, step_raw

SETS = (("level0", "characterize-compile-level0"), ("level1", "characterize-compile-level1"))
STATES = ("cold", "warm")
SOURCE_LINE = (
    "builds per cache key: no source counts them. `dsy_state_cache_misses` has no label and the "
    "compile pool exports no `dsy_worker_task_seconds` series, so a batch's builds are the compile "
    "cache entries it added, and `compile_claim` holds one row per claimed key, so it gives the "
    "distinct keys of a batch, not the builds of one key: a labelled builds counter is a revisit "
    "of the workflow lane (#12) and the cache-collapse criterion of the soak waits for it"
)
POOL = 'pool="compile",exit_class="ok"'


@dataclass(frozen=True)
class Probes:
    """What the point reads in the database. Replaced in a test."""

    sql: Sql = psql

    def claim_rows(self) -> int:
        return count(self.sql, "select count(*) from compile_claim")

    def cache_entries(self) -> int:
        return count(self.sql, "select count(*) from artifact where kind = 'compile-cache'")

    def wasm_bytes(self) -> list[int]:
        """The size of the component each live cache entry points at."""
        out = self.sql(
            "select c.size from artifact e join artifact c on c.uri = e.wasm_uri "
            "where e.kind = 'compile-cache' and e.deleted_at is null order by e.row_id"
        )
        return [int(line) for line in out.splitlines() if line]


def counter(live: Live, expr: str) -> dict[str, float]:
    """An instant query as its value by pod."""
    return {a["metric"].get("pod", ""): float(a["value"][1]) for a in live.instant(expr)}


def builds_by_pod(live: Live, at: float) -> dict[str, float]:
    return counter(live, f"sum by (pod)(dsy_worker_task_seconds_count{{{POOL}}} @ {at:.0f})")


def misses_gauge(live: Live) -> float:
    answer = live.instant("sum(dsy_state_cache_misses)")
    return float(answer[0]["value"][1]) if answer else 0.0


def cpu_expr(start: float, end: float) -> str:
    pods = 'pod=~"compile-worker-.*",container!=""'
    return (
        f"sum by (pod)(increase(container_cpu_usage_seconds_total{{{pods}}}"
        f"[{int(end - start)}s] @ {int(end)}))"
    )


def compile_slots(live: Live) -> int:
    return int(live.deployment_facts(COMPILE)["replicas"] or 0)


def batch_scenario(preset: str, stamp: str, presets: Path):
    scenario, findings = parse(read(presets / f"{preset}.yaml"))
    if scenario is None or any(not f.warning for f in findings):
        raise StepFailed(f"{preset}: {[f.line() for f in findings]}")
    document = scenario.model_dump(mode="json", by_alias=True)
    for shape in document["shapes"]:
        shape["bundle"]["name"] = f"{shape['bundle']['name']}-{stamp}"
    return type(scenario).model_validate(document)


def sweep_compile(
    ctx: Context,
    live: Live,
    fetch: Callable[[str, float, float, int], list[dict]],
    presets: Path = PRESETS,
    probes: Probes | None = None,
    announce: Callable[[str], None] = print,
) -> dict:
    """Each set of the fixed list in turn: a cold batch and then a warm batch over the same bundle,
    each with the builds it started, the claim rows and cache entries it added and the compile
    pod's cost."""
    probes = probes or Probes()
    announce(SOURCE_LINE)
    stamp = ctx.data_dir.name.removeprefix("compile-")
    slots = compile_slots(live)
    steps = []
    for name, preset in SETS:
        scenario = batch_scenario(preset, stamp.replace("_", "-"), presets)
        bundle = shapes.source_reference(scenario.shapes[0].bundle.name, 0)
        for state in STATES:
            key = f"{name}_{state}"
            claims, entries = probes.claim_rows(), probes.cache_entries()
            misses = misses_gauge(live)
            before = builds_by_pod(live, int(live.now()))
            step = step_raw(live, fetch, scenario, f"cmp-{stamp}-{key}", key, histograms=False)
            live.sleep(30)
            end = live.now()
            after = builds_by_pod(live, int(end))
            start = step["window"][0]
            step |= {
                "set": name,
                "state": state,
                "bundle_bytes": bundle["size"],
                "builds_by_pod": {pod: after[pod] - before.get(pod, 0.0) for pod in sorted(after)},
                "misses_gauge_delta": misses_gauge(live) - misses,
                "claim_rows_added": probes.claim_rows() - claims,
                "cache_entries_added": probes.cache_entries() - entries,
                "compile_task": histogram(live, "dsy_worker_task_seconds", start, end, POOL),
                "cpu_seconds": counter(live, cpu_expr(start, end)),
            }
            steps.append(step)
    return {
        "steps": steps,
        "compile_slots": slots,
        "wasm_bytes": probes.wasm_bytes(),
        "source_line": SOURCE_LINE,
    }


def builds(step: dict) -> float:
    return float(step["cache_entries_added"])


def measure_compile(raw: dict) -> list[Measurement]:
    out: list[Measurement] = []
    for step in raw["steps"]:
        key, ledger = step["key"], step["ledger"]
        n = builds(step)
        out += [
            scalar(f"{key}_builds", "builds", n,
                   "rise of dsy_worker_task_seconds_count{pool=compile} over the batch"),
            scalar(f"{key}_misses_gauge_delta", "tasks", step["misses_gauge_delta"],
                   "dsy_state_cache_misses after the batch minus before: the gauge is refreshed "
                   "by state-inputs, so it can lag the batch"),
            scalar(f"{key}_claim_rows_added", "keys", step["claim_rows_added"],
                   "count(*) of compile_claim after the batch minus before"),
            scalar(f"{key}_batch_jobs_per_s", "jobs/s",
                   achieved_rate(ledger["accepted_at"], ledger["terminal_at"]),
                   "ledger: jobs ended per second from the first acceptance to the last end"),
            scalar(f"{key}_bundle_bytes", "bytes", step["bundle_bytes"],
                   "the source bundle's size as dsy-load uploads it"),
        ]  # fmt: skip
        if n > 0:
            cpu = sum(step["cpu_seconds"].values())
            out.append(
                scalar(f"{key}_cpu_seconds_per_build", "cpu-s", cpu / n,
                       "increase of container_cpu_usage_seconds_total of the compile pods over "
                       "the batch, divided by its builds; the pod also runs its own idle work")
            )  # fmt: skip
        wall = _histogram_measurement(f"{key}_build_wall_s", "s", step["compile_task"])
        if wall is not None:
            out.append(wall)
        for pod, value in enumerate(step["builds_by_pod"].values(), 1):
            out.append(
                scalar(f"{key}_pod{pod}_builds", "builds", value,
                       "rise of the compile task count of one compile pod, in name order")
            )  # fmt: skip
        series, _ = _series_measurements(step, Window(*step["window"], warmup_s=0))
        out += [m for m in series if "compile" in m.name]
    for i, size in enumerate(raw["wasm_bytes"], 1):
        query = "artifact size of the component a live compile-cache entry points at"
        out.append(scalar(f"wasm_size_{i}_bytes", "bytes", size, query))
    query = "replicas of the compile-worker Deployment"
    out.append(scalar("compile_slots", "slots", raw["compile_slots"], query))
    return out


def one_build_per_key(raw: dict) -> bool:
    """A cold batch over one shared bundle builds its key once, which is below the compile slots,
    and a warm batch builds nothing."""
    cold = [s for s in raw["steps"] if s["state"] == "cold"]
    warm = [s for s in raw["steps"] if s["state"] == "warm"]
    return all(builds(s) <= raw["compile_slots"] for s in cold) and all(
        builds(s) == 0 for s in warm
    )


def invariants(raw: dict) -> Invariants:
    steps = raw["steps"]
    return Invariants(
        no_job_lost=all(s["ledger"]["succeeded"] >= s["ledger"]["jobs"] for s in steps),
        no_job_doubled=not any(s["ledger"]["duplicates"] for s in steps),
        caps_hold=all(builds(s) <= raw["compile_slots"] for s in steps if s["state"] == "cold"),
    )


def detail(report, raw: dict) -> list[str]:
    by_name = {m.name: m for m in report.measurements}
    lines = [
        "## Builds per batch of 100 jobs",
        "",
        raw["source_line"] + ".",
        "",
        f"Compile slots: {raw['compile_slots']}.",
        "",
        "| set | batch | builds | claim rows added | cache entries added | jobs/s "
        "| s per build (p50) | CPU s per build |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for step in raw["steps"]:
        key = step["key"]
        wall = by_name.get(f"{key}_build_wall_s")
        cpu = by_name.get(f"{key}_cpu_seconds_per_build")
        lines.append(
            f"| {step['set']} | {step['state']} | {builds(step):g} | {step['claim_rows_added']} "
            f"| {step['cache_entries_added']} | {by_name[f'{key}_batch_jobs_per_s'].p50:.3f} "
            f"| {'n/a' if wall is None else f'{wall.p50:.1f}'} "
            f"| {'n/a' if cpu is None else f'{cpu.p50:.1f}'} |"
        )
    if all(builds(s) == 0 for s in raw["steps"]):
        lines += [
            "",
            "No batch built anything, cold or warm: a bundle with a new name added no cache entry "
            "and no claim row, so every one of the 400 jobs hit the cache and the cold and warm "
            "batches were not told apart. The cost of one build and the one-build-per-key rule "
            "are not measured by this run.",
        ]
        return lines
    lines += [
        "",
        "A cold batch builds its bundle once, at most the compile slot count, and a warm batch "
        f"builds none: {'held' if one_build_per_key(raw) else 'did not hold'}.",
    ]
    return lines


publish.PROFILES["compile"] = publish.Profile(
    presets=tuple(p for _, p in SETS),
    slots={"compile": 1, "simulate": 1},
    invariants=invariants,
    detail=detail,
)
