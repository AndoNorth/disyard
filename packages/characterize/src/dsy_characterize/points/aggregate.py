"""The aggregate point: duration and peak memory of one aggregate-only job over 1,000, 10,000 and
100,000 results, the time of 100,000 compile cache lookups and of 100,000 small result objects.

The results are generated fixtures put into the object store, so no simulate job runs, and the
index over them is uploaded and submitted as `dsy-load aggregate` does. A size whose job reaches a
limit of the aggregate pool ends the sweep: the larger sizes are `not_run` and name that limit.
The sizes run are `DSY_P2_AGGREGATE_SIZES` (comma separated), all three by default.
"""

import os
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass

import dsy_keys
from dsy_loadgen import aggregate_only as agg
from dsy_loadgen.reconcile import Reads, SystemClock
from dsy_loadgen.scenario import parse, read

from ..model import FirstLimit, Invariants, Measurement, Row
from ..registry import Context
from . import publish
from .db import timed
from .live import CONTEXT, Live, StepFailed
from .measure import scalar
from .sweeps import PRESETS

SIZES = (1_000, 10_000, 100_000)
SIZES_ENV = "DSY_P2_AGGREGATE_SIZES"
LOOKUPS = 100_000
PRESET = "characterize-aggregate"
AGGREGATE_POOL = "dsy-workers/aggregate-worker"
# What reading the results of 100,000 jobs took through the dispatch API (the load CLI evidence).
READ_100K_S = 158.6
BATCH = "p2-aggregate"
OBJECT_STORE = "dsy-infra", "svc/objectstore", 8333
PUT_THREADS = 16
JOB_TIMEOUT_S = 3600.0
LOOKUP_SQL = (
    "do $$ begin for i in 1..{n} loop perform 1 from artifact c where c.kind = 'compile-cache' "
    "and c.cache_key = encode(sha256(convert_to(i::text, 'UTF8')), 'hex') "
    "and c.deleted_at is null; end loop; end $$;"
)


@dataclass
class Fixtures:
    """What the point drives outside Prometheus. Replaced in a test."""

    # The index entries of `count` generated results of a tenant, and the seconds their puts took.
    put_results: Callable[[int, str], tuple[list[dict], float]]
    # The seconds `count` compile cache lookups took.
    lookups: Callable[[int], float]
    # Builds, uploads and submits the index of `entries` and waits for the job: the job as the API
    # answered it, with the seconds of the build and of the job.
    aggregate: Callable[[list[dict], str, str], dict]


def sizes_to_run(env: dict[str, str] | None = None) -> tuple[int, ...]:
    env = os.environ if env is None else env
    given = env.get(SIZES_ENV)
    if not given:
        return SIZES
    chosen = tuple(int(x) for x in given.split(",") if x.strip())
    unknown = [n for n in chosen if n not in SIZES]
    if unknown:
        raise StepFailed(f"{SIZES_ENV}: {unknown} are not among {SIZES}")
    return chosen


def classify(job: dict, oom: bool, past_deadline: bool) -> dict | None:
    """The first limit of an aggregate job, by the vocabulary of the limit detector: the pod killed
    for memory, or a job that failed because the worker stopped it at the pool's deadline. A job
    that fails in any other way is not a limit but a broken fixture or a broken pool, so it raises
    and no report is made."""
    if oom:
        return {"component": "aggregate", "signal": "oom_killed"}
    if job["status"] == "succeeded":
        return None
    if past_deadline:
        return {"component": "aggregate", "signal": "deadline_exceeded"}
    raise StepFailed(f"the aggregate job ended {job['status']}, which is no limit of the pool")


def trigger_line(job_s: float | None, stopped: dict | None = None) -> str:
    """Whether the last job of a batch should start the aggregate on its own, which pays when the
    aggregate-only job costs more than the read of 100,000 jobs it replaces. A job stopped at a
    limit never finished, so it decides nothing; `stopped` is that step."""
    if stopped is not None:
        limit = stopped["limit"]
        return (
            "automatic aggregate trigger: not decided, the 100,000-result job stopped at "
            f"{limit['component']} {limit['signal']} after {stopped['job_s']:.1f} s"
        )
    if job_s is None:
        return "automatic aggregate trigger: not decided, the 100,000-result job did not run"
    verdict = "needed" if job_s > READ_100K_S else "not needed"
    comparison = "above" if job_s > READ_100K_S else "within"
    return (
        f"automatic aggregate trigger: {verdict}; the aggregate-only job over 100,000 results "
        f"took {job_s:.1f} s, {comparison} the {READ_100K_S} s read of 100,000 jobs"
    )


def peak_memory_mib(live: Live, start: float, end: float) -> float | None:
    span = max(int(end - start), 15)
    answer = live.instant(
        "max(max_over_time(container_memory_working_set_bytes"
        f'{{pod=~"aggregate-worker-.*",container!=""}}[{span}s] @ {int(end)}))/1048576'
    )
    return float(answer[0]["value"][1]) if answer else None


def rows_per_result(live: Live, start: float, end: float) -> float | None:
    span = max(int(end - start), 15)
    rows = live.instant(f"sum(increase(dsy_worker_aggregate_rows_total[{span}s] @ {int(end)}))")
    inputs = live.instant(f"sum(increase(dsy_worker_aggregate_inputs_total[{span}s] @ {int(end)}))")
    if not rows or not inputs or float(inputs[0]["value"][1]) <= 0:
        return None
    return float(rows[0]["value"][1]) / float(inputs[0]["value"][1])


def was_killed(live: Live, start: float, end: float) -> bool:
    span = max(int(end - start), 15)
    answer = live.instant(
        "sum(increase(kube_pod_container_status_restarts_total"
        f'{{pod=~"aggregate-worker-.*"}}[{span}s] @ {int(end)}))'
    )
    return bool(answer) and float(answer[0]["value"][1]) > 0


def ran_past_deadline(live: Live, start: float, end: float) -> bool:
    """Whether an aggregate task attempt in the window ended `aggregate_timeout`. The job status of
    a failed job carries no task detail, so the worker's own count of exit classes says why."""
    span = max(int(end - start), 15)
    answer = live.instant(
        "sum(increase(dsy_worker_tasks_total"
        f'{{pool="aggregate",exit_class="aggregate_timeout"}}[{span}s] @ {int(end)}))'
    )
    return bool(answer) and float(answer[0]["value"][1]) > 0


def sweep_aggregate(
    ctx: Context,
    live: Live,
    fetch: Callable[[str, float, float, int], list[dict]],
    fixtures: Fixtures | None = None,
    announce: Callable[[str], None] = print,
    sizes: tuple[int, ...] | None = None,
) -> dict:
    run = sizes_to_run() if sizes is None else sizes
    stamp = ctx.data_dir.name.removeprefix("aggregate-")
    memory_limit = live.deployment_facts(AGGREGATE_POOL)["limits"].get("memory")
    with _fixtures(fixtures) as use:
        lookups_s = use.lookups(LOOKUPS)
        announce(f"{LOOKUPS} compile cache lookups: {lookups_s:.2f} s")
        steps, not_run, stopped = [], [], None
        for n in SIZES:
            if n not in run:
                not_run.append({"results": n, "reason": f"not selected in {SIZES_ENV}"})
                continue
            if stopped:
                not_run.append({"results": n, "reason": f"stopped at {stopped}"})
                continue
            entries, put_s = use.put_results(n, "acme")
            announce(f"{n} results put in {put_s:.1f} s")
            start = live.now()
            job = use.aggregate(entries, "acme", f"agg-{stamp}-{n}")
            live.sleep(30)
            end = live.now()
            limit = classify(job, was_killed(live, start, end), ran_past_deadline(live, start, end))
            steps.append(
                {
                    "results": n,
                    "put_s": put_s,
                    "index_build_s": job["index_build_s"],
                    "job_s": job["job_s"],
                    "status": job["status"],
                    "window": [start, end],
                    "peak_memory_mib": peak_memory_mib(live, start, end),
                    "rows_per_result": rows_per_result(live, start, end),
                    "limit": limit,
                }
            )
            if limit:
                stopped = f"the {n}-result case: {limit['component']} {limit['signal']}"
                announce(f"first limit: {stopped}")
    return {
        "steps": steps,
        "not_run": not_run,
        "lookups": LOOKUPS,
        "lookups_s": lookups_s,
        "memory_limit": memory_limit,
        "put_threads": PUT_THREADS,
    }


def measure_aggregate(raw: dict) -> list[Measurement]:
    out = [
        scalar("cache_lookup_s", "s", raw["lookups_s"] / raw["lookups"],
               f"psql \\timing of {raw['lookups']} lookups of lookup_cache_entry's statement "
               "inside the database, divided by the lookups"),
    ]  # fmt: skip
    for step in raw["steps"]:
        k = f"n{step['results']}"
        out += [
            scalar(f"{k}_put_s_per_object", "s", step["put_s"] / step["results"],
                   f"seconds to put the results with {raw['put_threads']} threads, per object"),
            scalar(f"{k}_index_build_s", "s", step["index_build_s"],
                   "seconds to build the index of the results in memory"),
            scalar(f"{k}_aggregate_job_s", "s", step["job_s"],
                   "seconds from the submit of the aggregate job to its end status"),
        ]  # fmt: skip
        if step["peak_memory_mib"] is not None:
            out.append(
                scalar(f"{k}_peak_memory_mib", "MiB", step["peak_memory_mib"],
                       "max over the job's window of the aggregate pod's working set (cAdvisor)")
            )  # fmt: skip
        if step["rows_per_result"] is not None:
            out.append(
                scalar(f"{k}_rows_per_result", "rows", step["rows_per_result"],
                       "increase of dsy_worker_aggregate_rows_total over increase of "
                       "dsy_worker_aggregate_inputs_total in the job's window")
            )  # fmt: skip
    return out


def decided_job_s(raw: dict) -> float | None:
    return next(
        (s["job_s"] for s in raw["steps"] if s["results"] == SIZES[-1] and not s["limit"]), None
    )


def stopped_last_step(raw: dict) -> dict | None:
    return next((s for s in raw["steps"] if s["results"] == SIZES[-1] and s["limit"]), None)


def invariants(raw: dict) -> Invariants:
    # A job that ended at a limit is a finding about the pool, not a lost job.
    lost = any(s["status"] != "succeeded" and not s["limit"] for s in raw["steps"])
    return Invariants(no_job_lost=not lost, no_job_doubled=True, caps_hold=True)


def rows(raw: dict, measurements: list[Measurement]) -> list[Row]:
    out = []
    for step in raw["steps"]:
        limit = step["limit"]
        out.append(
            Row(
                variant=f"aggregate over {step['results']:,} results",
                result="stopped" if limit else "completed",
                jobs_per_s=None,
                peak_memory_mib=step["peak_memory_mib"],
                peak_disk_mib=None,
                first_limit=FirstLimit(**limit) if limit else None,
            )
        )
    for skipped in raw["not_run"]:
        out.append(
            Row(
                variant=f"aggregate over {skipped['results']:,} results",
                result="not_run",
                jobs_per_s=None,
                peak_memory_mib=None,
                peak_disk_mib=None,
                first_limit=None,
                reason=skipped["reason"],
            )
        )
    return out


def detail(report, raw: dict) -> list[str]:
    lines = [
        "## Aggregate-only job by result count",
        "",
        "| results | put s per object | index build s | job s | peak memory MiB "
        "| rows per result | limit |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in raw["steps"]:
        fmt = lambda v, spec: "n/a" if v is None else format(v, spec)  # noqa: E731
        limit = f"{s['limit']['component']} {s['limit']['signal']}" if s["limit"] else "none"
        lines.append(
            f"| {s['results']:,} | {s['put_s'] / s['results']:.4f} | {s['index_build_s']:.2f} "
            f"| {s['job_s']:.1f} | {fmt(s['peak_memory_mib'], '.0f')} "
            f"| {fmt(s['rows_per_result'], '.2f')} | {limit} |"
        )
    lines += ["", f"Aggregate pod memory limit: {raw['memory_limit']}."]
    for n in raw["not_run"]:
        lines += ["", f"Not run at {n['results']:,} results: {n['reason']}."]
    lines += [
        "",
        f"{raw['lookups']:,} compile cache lookups took {raw['lookups_s']:.2f} s, "
        f"{raw['lookups_s'] / raw['lookups'] * 1e6:.1f} us each.",
        "",
        trigger_line(decided_job_s(raw), stopped_last_step(raw)) + ".",
    ]
    return lines


# The real seams.


def result_document(i: int) -> bytes:
    """A small result the aggregate pool accepts: the pool parses each one as dsy.sim.v1, which
    the random bytes of the artifact client's own bench are not."""
    from io import BytesIO

    from dsy_kernel.writer import write

    sink = BytesIO()
    write(sink, i, [{"id": "main", "kind": "scalar", "rows": [{"name": "n", "value": i}]}])
    return sink.getvalue()


def put_results_through(client, count: int, tenant: str) -> tuple[list[dict], float]:
    from concurrent.futures import ThreadPoolExecutor

    from dsy_artifactclient import bench
    from dsy_artifactclient.models import IndexEntry

    width = len(str(count - 1))

    def put(i: int):
        return client.put_attempt(
            result_document(i), "result", bench.NAME, bench.producer(i, width), tenant,
            bench.BATCH, i,
        )  # fmt: skip

    started = time.monotonic()
    with ThreadPoolExecutor(PUT_THREADS) as pool:
        references = list(bench.ordered(pool, put, range(count)))
    seconds = time.monotonic() - started
    entries = [
        IndexEntry(task=bench.task_id(i, width), status="succeeded", reference=ref).model_dump(
            mode="json", exclude_none=True
        )
        for i, ref in enumerate(references)
    ]
    return entries, seconds


def aggregate_through(endpoint: str, control: str, scenario) -> Callable[[list, str, str], dict]:
    def run(entries: list[dict], tenant: str, key: str) -> dict:
        clock = SystemClock()
        job_id = dsy_keys.job_id(tenant, f"{key}/0")
        started = time.monotonic()
        data, reference = agg.build(entries, tenant, job_id)
        index_build_s = time.monotonic() - started
        document = agg.template(reference, "digest_list")
        base = f"http://{endpoint}"
        agg.upload(base, tenant, data, reference)
        submitted = time.monotonic()
        agg.submit(base, tenant, key, document, scenario)
        job = agg.wait_for(
            Reads(base, f"http://{control}"), tenant, job_id, clock, 10.0, JOB_TIMEOUT_S
        )
        return {
            "status": job["status"],
            "index_build_s": index_build_s,
            "job_s": time.monotonic() - submitted,
        }

    return run


@contextmanager
def _fixtures(given: Fixtures | None):
    if given is not None:
        yield given
        return
    from dsy_artifactclient.client import ArtifactClient
    from dsy_clusterkit import store_credentials
    from dsy_faults.alerts import forwarded
    from dsy_loadgen.commands.reconcile import CONTROL_ENDPOINT

    from ..report.runner import dispatch_endpoint

    scenario, findings = parse(read(PRESETS / f"{PRESET}.yaml"))
    if scenario is None:
        raise StepFailed(f"{PRESET}: {[f.line() for f in findings]}")
    namespace, target, port = OBJECT_STORE
    with forwarded(CONTEXT, namespace, target, port) as address:
        client = ArtifactClient(address, store_credentials()["simulate"])
        yield Fixtures(
            put_results=lambda n, tenant: put_results_through(client, n, tenant),
            lookups=lambda n: timed(LOOKUP_SQL.format(n=n)),
            aggregate=aggregate_through(dispatch_endpoint(), CONTROL_ENDPOINT, scenario),
        )


publish.PROFILES["aggregate"] = publish.Profile(
    presets=(PRESET,),
    slots={"aggregate": 1},
    invariants=invariants,
    detail=detail,
    rows=rows,
)
