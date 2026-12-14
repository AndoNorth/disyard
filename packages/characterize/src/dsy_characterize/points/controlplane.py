"""The `controlplane` point: the dispatch API and the state behind it at batch sizes up to 100,000
jobs.

A batch is submitted in one call per bundle variant, then one job is cancelled at the full depth
and the whole batch after it, and the run drains. The cost of each stage is read from the ledger,
the Prometheus series of the window and Postgres' own statistics. A batch size that is not run is
recorded with the reason, so a run sized to the time available says what it left out.
"""

import json
import os
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from dsy_loadgen import cli, matrix
from dsy_loadgen.client import CHUNK_BYTES
from dsy_loadgen.commands.reconcile import CONTROL_ENDPOINT
from dsy_loadgen.ledger import RunDir, read
from dsy_loadgen.models import ENTRIES_MAX, Scenario

from ..model import Invariants, Measurement, Report
from ..registry import Context
from ..report.collect import Series, Window
from .live import Live, StepFailed
from .measure import scalar
from .publish import PROFILES, Profile
from .sweeps import PRESETS, _series_measurements, load_points

PRESET = "characterize-controlplane"
SELECT_ENV = "DSY_CONTROLPLANE_SIZES"
# What the load CLI exit test measured for one call of 100,000 jobs on `ci`, two runs of its step 12
# (docs/delivery/epics/21-load-cli-evidence/final/README.md). The earlier session took 1,157.69 s.
LOAD_CLI_ACCEPT_S = (145.3, 149.2)
SQL_SETTLE_S = 15
QUIET_WAIT_S = 900.0
QUIET_POLL_S = 15
SAMPLE_S = 15
FAILING = ("lost", "duplicated", "unknown", "stuck", "unexpected")


@dataclass
class Plane:
    """What the point does outside Prometheus. Each field is replaced in a test."""

    submit: Callable[[Scenario, str], None]
    cancel: Callable[[str, list[str]], float]
    drain: Callable[[str], dict[str, int]]
    ledger: Callable[[str], dict[str, Any]]
    sql: Callable[[str], str]


def read_ledger(run_id: str) -> dict[str, Any]:
    """What the ledger of a submit shows: when the first call was sent and the last answer came
    back, the calls and their sizes, the outcomes, and the first accepted job and its group."""
    lines, _ = read(RunDir(run_id).ledger)
    requests = [x for x in lines if x.kind == "request"]
    entries = [x for x in lines if x.kind == "entry"]
    accepted = [x for x in entries if x.outcome == "accepted"]
    if not requests or not accepted:
        raise StepFailed(f"{run_id}: the ledger holds no accepted job")

    def epoch(value: datetime) -> float:
        return value.timestamp()

    return {
        "first_request_at": min(epoch(x.ts) for x in requests),
        "last_answer_at": max(epoch(x.ts) for x in entries),
        "calls": len(requests),
        "largest_call": max(x.entries for x in requests),
        "accepted": len(accepted),
        "rejected": sum(1 for x in entries if x.outcome == "rejected"),
        "duplicate": sum(1 for x in entries if x.outcome == "duplicate"),
        "first_job_id": accepted[0].job_id,
        "group": requests[0].group,
    }


def real_plane(directory: Path, endpoint: str, control: str = CONTROL_ENDPOINT) -> Plane:
    def submit(scenario: Scenario, run_id: str) -> None:
        import yaml

        path = directory / f"{run_id}.yaml"
        path.write_text(
            yaml.safe_dump(scenario.model_dump(mode="json", by_alias=True, exclude_none=True))
        )
        code = cli.main(["run", str(path), "--run-id", run_id, "--endpoint", endpoint])
        if code != 0:
            raise StepFailed(f"dsy-load run {run_id} exited {code}")

    def cancel(run_id: str, target: list[str]) -> float:
        import time

        started = time.time()
        code = cli.main(
            ["control", run_id, "cancel", *target, "--endpoint", endpoint,
             "--control-endpoint", control]
        )  # fmt: skip
        if code != 0:
            raise StepFailed(f"dsy-load control {run_id} cancel {target} exited {code}")
        return time.time() - started

    def drain(run_id: str) -> dict[str, int]:
        code = cli.main(
            ["reconcile", run_id, "--wait", "--endpoint", endpoint, "--control-endpoint", control]
        )
        report = json.loads((RunDir(run_id).path / "reconcile.json").read_text())
        counts = report["counts"]
        if code != 0 and not any(counts[name] for name in FAILING if name in counts):
            raise StepFailed(f"dsy-load reconcile {run_id} exited {code}")
        return counts

    def sql(query: str) -> str:
        done = subprocess.run(
            ["kubectl", "--context=kind-dsy", "-n", "dsy-infra", "exec", "appdb-0", "--",
             "psql", "-U", "postgres", "-At", "-c", query],
            capture_output=True, text=True, check=False,
        )  # fmt: skip
        if done.returncode != 0:
            raise StepFailed(f"psql: {done.stderr.strip()}")
        return done.stdout.strip()

    return Plane(submit, cancel, drain, read_ledger, sql)


ROWS_QUERY = (
    "select coalesce(sum(n_tup_ins) filter (where relname = 'accepted_job'), 0), "
    "coalesce(sum(n_tup_ins) filter (where relname like 'event%'), 0) "
    "from pg_stat_user_tables"
)


def read_rows(plane: Plane, live: Live) -> dict[str, float]:
    """Rows inserted so far into the accepted-job table and the event tables, from Postgres'
    own statistics, which lag the inserts by about a second."""
    live.sleep(SQL_SETTLE_S)
    accepted, events = plane.sql(ROWS_QUERY).split("|")
    return {"at": live.now(), "accepted_job": float(accepted), "event": float(events)}


def control_series(key: str) -> list[Series]:
    return [
        Series(f"{key}_ingest_lag_s", "s", "max(dsy_state_event_ingest_lag_seconds)"),
        Series(f"{key}_outbox_oldest_s", "s", "max(dsy_control_outbox_oldest_seconds)"),
        Series(f"{key}_outbox_jobs", "jobs", "max(dsy_control_outbox_jobs)"),
        Series(f"{key}_unpublished_jobs", "jobs", "max(dsy_dispatch_unpublished_jobs)"),
        Series(
            f"{key}_accepted_jobs_per_s",
            "jobs/s",
            'sum(rate(dsy_dispatch_jobs_total{outcome="accepted"}[1m]))',
        ),
        Series(f"{key}_task_pulls_per_s", "pulls/s", "sum(rate(poll_success[1m]))"),
        Series(
            f"{key}_dispatch_cpu_cores",
            "cores",
            'sum(rate(container_cpu_usage_seconds_total{pod=~"dispatch-.*",container!=""}[1m]))',
        ),
    ]


def first_value(answer: list[dict]) -> float | None:
    return float(answer[0]["value"][1]) if answer else None


def gain(live: Live, expr: str, start: float, end: float) -> float | None:
    at_end = f"sum({expr} @ {end:.0f})"
    at_start = f"sum({expr} @ {start:.0f})"
    return first_value(live.instant(f"({at_end} - {at_start}) or {at_end}"))


QUIET_QUERIES = {
    "live jobs": "sum(dsy_admission_live_jobs)",
    "open jobs": "max(dsy_admission_open_jobs)",
    "paused jobs": "sum(dsy_admission_paused_jobs)",
    "control outbox": "max(dsy_control_outbox_jobs)",
    "unpublished jobs": "max(dsy_dispatch_unpublished_jobs)",
}


def quiet(live: Live) -> dict[str, Any]:
    """Waits until admission holds no job and nothing waits to be published or controlled, or the
    limit passes; the findings name each gauge that was not zero at the end."""
    deadline = live.now() + QUIET_WAIT_S
    while True:
        findings = []
        for name, expr in QUIET_QUERIES.items():
            value = first_value(live.instant(expr))
            if value is None:
                findings.append(f"{name}: not read")
            elif value != 0:
                findings.append(f"{name}: {value:g}")
        if not findings or live.now() >= deadline:
            return {"passed": not findings, "findings": findings}
        live.sleep(QUIET_POLL_S)


def selection(value: str | None, names: list[str]) -> frozenset[str]:
    if not value:
        return frozenset(names)
    wanted = frozenset(n.strip() for n in value.split(",") if n.strip())
    if wanted - set(names):
        raise StepFailed(f"{SELECT_ENV} names {sorted(wanted - set(names))}, the sizes are {names}")
    return wanted


def run_size(
    live: Live,
    fetch: Callable[[str, float, float, int], list[dict]],
    plane: Plane,
    scenario: Scenario,
    run_id: str,
    key: str,
) -> dict[str, Any]:
    started = live.now()
    before = read_rows(plane, live)
    step: dict[str, Any] = {"key": key, "jobs": scenario.jobs, "window": [started, started]}
    try:
        submit_at = live.now()
        plane.submit(scenario, run_id)
        shown = plane.ledger(run_id)
        accepted_at = live.now()
        # Both reads are of the accepted batch at its full depth, before anything is cancelled.
        oldest = first_value(live.instant("max(approximate_backlog_age_seconds)"))
        step["freshness"] = {
            "backlog_age_s": oldest,
            "ledger_oldest_accepted_s": accepted_at - shown["first_request_at"],
        }
        step["accept"] = {
            "seconds": shown["last_answer_at"] - shown["first_request_at"],
            "wall_seconds": accepted_at - submit_at,
            **{k: shown[k] for k in ("calls", "largest_call", "accepted", "rejected", "duplicate")},
        }
        after_accept = read_rows(plane, live)
        step["control_single_job_s"] = plane.cancel(run_id, ["--job", shown["first_job_id"]])
        step["control_batch_s"] = plane.cancel(run_id, ["--group", shown["group"]])
        drain_started = live.now()
        step["reconcile"] = plane.drain(run_id)
        step["drain_s"] = live.now() - drain_started
    except StepFailed as error:
        step["failed"] = str(error)
        return step
    live.sleep(SQL_SETTLE_S)
    ended = live.now()
    step["window"] = [started, ended]
    step["rows"] = {"before": before, "after_accept": after_accept, "after": read_rows(plane, live)}
    step["history_events"] = {
        "sum": gain(live, "dsy_workflow_history_events_sum", started, ended),
        "count": gain(live, "dsy_workflow_history_events_count", started, ended),
    }
    step["queues"] = first_value(live.instant("count(count by (taskqueue)(poll_success))"))
    series: dict[str, Any] = {}
    for s in control_series(key):
        try:
            series[s.name] = {
                "unit": s.unit,
                "query": s.query,
                "answer": fetch(s.query, started, ended, SAMPLE_S),
            }
        except Exception as error:
            series[s.name] = {"unit": s.unit, "query": s.query, "error": str(error)}
    step["series"] = series
    step["quiet"] = quiet(live)
    return step


def sweep_controlplane(
    ctx: Context,
    live: Live,
    fetch: Callable[[str, float, float, int], list[dict]],
    presets: Path = PRESETS,
    plane: Plane | None = None,
    env: Mapping[str, str] | None = None,
) -> dict:
    from ..report.runner import dispatch_endpoint

    plane = plane or real_plane(ctx.data_dir, dispatch_endpoint())
    scenario, points = load_points(PRESET, presets)
    chosen = selection(
        (os.environ if env is None else env).get(SELECT_ENV), [p.name for p in points]
    )
    stamp = ctx.data_dir.name.removeprefix("controlplane-")
    steps, not_run = [], []
    for point in points:
        if point.name not in chosen:
            not_run.append(
                {"point": point.name, "jobs": point.jobs, "reason": f"not in {SELECT_ENV}"}
            )
            continue
        steps.append(
            run_size(
                live,
                fetch,
                plane,
                matrix.derive(scenario, point),
                f"cp-{stamp}-{point.name}",
                point.name,
            )
        )
    return {
        "steps": steps,
        "not_run": not_run,
        "chunk_bytes": CHUNK_BYTES,
        "entries_max": ENTRIES_MAX,
    }


def _rate(delta: float | None, seconds: float) -> float | None:
    return None if delta is None or seconds <= 0 else delta / seconds


def measure_controlplane(raw: dict) -> list[Measurement]:
    out: list[Measurement] = []
    for step in raw["steps"]:
        if "failed" in step:
            continue
        key, jobs = step["key"], step["jobs"]
        accept = step["accept"]
        seconds = max(accept["seconds"], 1e-9)
        entries = [
            ("accept_s", "s", accept["seconds"], "ledger: first call sent to last answer"),
            ("accept_entries_per_s", "jobs/s", accept["accepted"] / seconds, "ledger"),
            ("largest_call_entries", "entries", accept["largest_call"], "ledger: request lines"),
            ("control_single_job_s", "s", step["control_single_job_s"],
             "dsy-load control cancel of one job at the full depth, wall time"),
            ("control_batch_s", "s", step["control_batch_s"],
             "dsy-load control cancel of the whole batch, wall time"),
            ("drain_s", "s", step["drain_s"], "dsy-load reconcile --wait after the cancel"),
        ]  # fmt: skip
        rows = step["rows"]
        accept_window = rows["after_accept"]["at"] - rows["before"]["at"]
        events = rows["after"]["event"] - rows["before"]["event"]
        accepted_inserts = rows["after_accept"]["accepted_job"] - rows["before"]["accepted_job"]
        entries += [
            ("event_rows_per_job", "rows", events / jobs,
             "pg_stat_user_tables n_tup_ins of the event tables over the batch size"),
            ("accepted_job_inserts_per_s", "rows/s",
             accepted_inserts / accept_window,
             "pg_stat_user_tables n_tup_ins of accepted_job over the submit window"),
        ]  # fmt: skip
        history = step["history_events"]
        if history["count"]:
            entries.append(
                ("history_events_per_workflow", "events", history["sum"] / history["count"],
                 "dsy_workflow_history_events gain: events per workflow that ran; a job cancelled "
                 "before admission has no workflow")
            )  # fmt: skip
        fresh = step["freshness"]
        if fresh["backlog_age_s"] is not None:
            entries += [
                ("backlog_age_s", "s", fresh["backlog_age_s"], "approximate_backlog_age_seconds"),
                ("ledger_oldest_accepted_s", "s", fresh["ledger_oldest_accepted_s"],
                 "ledger: age of the first accepted job when the backlog was read"),
            ]  # fmt: skip
        for name, unit, value, query in entries:
            out.append(scalar(f"{key}_{name}", unit, float(value), query))
        series, _ = _series_measurements(step, Window(*step["window"], warmup_s=0))
        out.extend(series)
    return out


def invariants(raw: dict) -> Invariants:
    steps = raw["steps"]
    lost = any(
        "failed" in s
        or any(s["reconcile"].get(n) for n in ("lost", "unknown", "stuck", "unexpected"))
        for s in steps
    )
    doubled = any("failed" not in s and s["reconcile"].get("duplicated") for s in steps)
    return Invariants(no_job_lost=not lost, no_job_doubled=not doubled, caps_hold=True)


def detail(report: Report, raw: dict) -> list[str]:
    low, high = LOAD_CLI_ACCEPT_S
    lines = [
        "## Batches",
        "",
        "| size | accept (s) | calls | largest call | event rows per job | control one job (s) "
        "| control batch (s) | drain (s) | quiet |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for step in raw["steps"]:
        if "failed" in step:
            lines.append(f"| {step['key']} | failed: {step['failed']} ||||||| |")
            continue
        rows = step["rows"]
        events = (rows["after"]["event"] - rows["before"]["event"]) / step["jobs"]
        a = step["accept"]
        quiet_now = (
            "yes" if step["quiet"]["passed"] else "no: " + "; ".join(step["quiet"]["findings"])
        )
        lines.append(
            f"| {step['jobs']:,} | {a['seconds']:.1f} | {a['calls']} | {a['largest_call']:,} "
            f"| {events:.1f} | {step['control_single_job_s']:.1f} | {step['control_batch_s']:.1f} "
            f"| {step['drain_s']:.0f} | {quiet_now} |"
        )
    lines += [
        "",
        f"The load CLI exit test accepted 100,000 jobs in {low} s and {high} s "
        "(`docs/delivery/epics/21-load-cli-evidence/final/README.md`), the figure to set beside "
        "the accept column.",
        f"The client sends each call as a chunked body of {raw['chunk_bytes']:,} bytes a chunk; "
        f"the API takes at most {raw['entries_max']:,} entries in one call.",
    ]
    for step in raw["steps"]:
        if "failed" in step:
            continue
        lines += [
            "",
            f"Backlog freshness at {step['jobs']:,} jobs: `approximate_backlog_age_seconds` "
            f"{step['freshness']['backlog_age_s']} s against "
            f"{step['freshness']['ledger_oldest_accepted_s']:.0f} s for the ledger's oldest "
            "accepted job.",
            f"Reconcile: {step['reconcile']}.",
        ]
    for n in raw["not_run"]:
        lines += ["", f"Not run: {n['jobs']:,} jobs, {n['reason']}."]
    lines += [
        "",
        "A job cancelled before admission starts no workflow, so history events are counted per "
        "workflow that ran, not per job.",
    ]
    return lines


PROFILES["controlplane"] = Profile(
    presets=(PRESET,),
    slots={"compile": 1, "simulate": 1},
    invariants=invariants,
    detail=detail,
)
