"""What the aggregate pool does with a malformed block, an input object that is gone, a result that
is too large to hold, and a worker that is deleted mid-run. Each test writes one record of the
catalogue."""

import json
import time

import pytest
import yaml
from dsy_acceptance.clients import api
from dsy_acceptance.e2e import negatives
from dsy_acceptance.failures.artifacts import cluster_reads as reads
from dsy_acceptance.failures.artifacts import events as ev
from dsy_acceptance.failures.artifacts import heavy_result, store, waits
from dsy_acceptance.failures.artifacts.scenario import Run
from dsy_acceptance.fixtures import bundles, jobs
from dsy_faults.bounds import REPO_ROOT
from dsy_workflow.harness import echo_params

ROOM = 3
AGGREGATE_POD = "app.kubernetes.io/name=aggregate-worker"
AGGREGATE = "aggregate-worker"
# Longer than the status poll, the read of the result and the forward to the store take.
SLOW = {"workload": "fault", "seed": 7, "args": {"mode": "slow_start", "seconds": 60}}
# Time for the jobs of a scenario to run to their end; no contract value.
DRAIN_S = 300.0
# What the heavy result takes from the simulate before the aggregate reads it.
HEAVY_S = 420.0
# Between what the pod holds before the reduce, about 205 MiB anonymous, and its peak on the heavy
# result, about 385 MiB, so the kernel kills the aggregate child and nothing else.
LOWERED_MIB = 300
# A scenario waits on several jobs and rollouts in turn, each to a deadline of its own. Their sum
# passes the default of the suite and stays under this timeout, so a wait that runs out fails the
# scenario before the timeout does. The signal method fails the test inside its body, so the
# scenario still writes its record and runs its cleanup; the default thread method ends the process
# and skips both.
pytestmark = pytest.mark.timeout(3600, method="signal")


def test_malformed_block(client: api.Api, events, batches):
    with Run("malformed_block") as run:
        negatives.malformed_block(client, events, batches)
        run.observe(
            "the existing check passed: the simulate ended, the aggregate refused its block as "
            "aggregate_parse_failed naming the simulate once, and the job ended failed"
        )
        source, _ = waits.fresh_source(client, "malformed")
        bad = jobs.two_chains(
            (source, source), (echo_params(), negatives.FAULT), allow_partial=True
        )
        bad_id = client.submit_one(bad, batches())
        bad_status = waits.until_terminal(client, bad_id, DRAIN_S)
        bad_rows = events(bad_id)
        run.observe(
            f"with partial results allowed a malformed block still ends the job "
            f"{bad_status['status']}: {ev.job_reason(bad_rows)}; the aggregate failed "
            f"{[a.reason[:90] for a in ev.failed_attempts(bad_rows, 'agg')]}"
        )
        missing = client.upload_source(bundles.missing_entry())
        rest = jobs.failing_second_chain(
            (source, missing), (echo_params(), echo_params()), allow_partial=True
        )
        rest_id = client.submit_one(rest, batches())
        rest_status = waits.until_terminal(client, rest_id, DRAIN_S)
        rest_rows = events(rest_id)
        summary = _summary(rest_status)
        run.observe(
            f"with partial results allowed and one chain failing its compile the job ended "
            f"{rest_status['status']}; the aggregate ran {len(ev.finished(rest_rows, 'agg'))} "
            f"time(s) and its summary lists missing {summary.get('missing')} of "
            f"{summary.get('inputs')} inputs"
        )
        parse_failed = any(
            a.reason.startswith("aggregate_parse_failed: b-sim")
            for a in ev.failed_attempts(bad_rows, "agg")
        )
        run.conclude(
            "pass"
            if parse_failed
            and bad_status["status"] == "failed"
            and rest_status["status"] == "partial"
            and summary.get("missing") == ["b-sim"]
            else "fail",
            {
                "no_job_lost": bad_status["status"] == "failed"
                and rest_status["status"] == "partial",
                "no_job_doubled": not ev.succeeded_twice(bad_rows)
                and not ev.succeeded_twice(rest_rows),
                "outputs_per_attempt": not ev.shared_result_keys(rest_status),
            },
            recovery_s=_agg_s(rest_rows),
        )


def test_aggregate_input_lost(client: api.Api, events, batches):
    with Run("aggregate_input_lost") as run:
        strict = _lose_input(client, events, batches, run, "strict", allow_partial=False)
        partial = _lose_input(client, events, batches, run, "partial", allow_partial=True)
        source, _ = waits.fresh_source(client, "lost-failed")
        missing = client.upload_source(bundles.missing_entry())
        document = jobs.failing_second_chain(
            (source, missing), (echo_params(), echo_params()), allow_partial=True
        )
        job_id = client.submit_one(document, batches())
        status = waits.until_terminal(client, job_id, DRAIN_S)
        summary = _summary(status)
        run.observe(
            f"an input task that failed, not an object that was lost, with partial results "
            f"allowed: job ended {status['status']} and its summary lists missing "
            f"{summary.get('missing')}"
        )
        refetched = strict.refetch_once and partial.refetch_once
        run.conclude(
            "pass"
            if refetched
            and strict.failed_once
            and partial.failed_once
            and status["status"] == "partial"
            and summary.get("missing") == ["b-sim"]
            else "fail",
            {
                "no_job_lost": strict.ended_failed and partial.ended_failed,
                "no_job_doubled": strict.once and partial.once,
                "outputs_per_attempt": strict.no_summary and partial.no_summary,
            },
            recovery_s=strict.typing_s,
        )


def test_aggregate_oom(client: api.Api, events, batches):
    with Run("aggregate_oom") as run:
        container, original = reads.container_memory(AGGREGATE)
        reads.set_container_memory(AGGREGATE, container, f"{LOWERED_MIB}Mi")
        try:
            _aggregate_oom(client, events, batches, run, container)
        finally:
            reads.set_container_memory(AGGREGATE, container, original)
            run.observe(
                f"cleanup: the aggregate worker's memory request and limit are back to {original} "
                f"and its pod is ready: {[p.name for p in reads.worker_pods(AGGREGATE_POD)]}"
            )


def _aggregate_oom(client: api.Api, events, batches, run: Run, container: str) -> None:
    pool_mib = _pool_mib()
    pod, worker = reads.pod_cgroups(AGGREGATE_POD, container)
    limit_mib = worker.read("memory.max") / 2**20
    run.observe(
        f"the aggregate worker's memory request and limit are lowered to {LOWERED_MIB} MiB for "
        f"this run, {limit_mib:.0f} MiB at its cgroup, against the {pool_mib} MiB of "
        f"contracts/temporal/pools.yaml"
    )
    before = reads.worker_pods(AGGREGATE_POD)
    source = client.upload_source(heavy_result.result_bundle(f"heavy-{time.time_ns()}"))
    document = heavy_result.document(api.template(source, echo_params()))
    job_id = client.submit_one(document, batches())
    peak = _peak_during_aggregate(client, job_id, pod)
    status = waits.until_terminal(client, job_id, HEAVY_S)
    rows = events(job_id)
    after = reads.worker_pods(AGGREGATE_POD)
    failed = ev.failed_attempts(rows, "agg")
    run.observe(
        f"job {job_id}: a result of {heavy_result.ROWS} rows; the aggregate ended "
        f"{status['status']} after {_agg_s(rows)} s; while it ran the pod's cgroup, which also "
        f"counts the pod's pause container, held at most {peak / 2**20:.0f} MiB against the "
        f"worker container's {limit_mib:.0f} MiB"
    )
    run.observe(
        f"aggregate worker pods before {[(p.name, p.restarts) for p in before]}, after "
        f"{[(p.name, p.restarts) for p in after]}"
    )
    reason = ev.job_reason(rows)
    killed = bool(failed) and all(a.reason.startswith("aggregate_oom:") for a in failed)
    reached = bool(failed)
    sibling_ok = False
    if reached:
        sibling_source, _ = waits.fresh_source(client, "agg-oom-sibling")
        sibling_id = client.submit_one(api.template(sibling_source, echo_params()), batches())
        sibling = waits.until_terminal(client, sibling_id, DRAIN_S)
        sibling_ok = sibling["status"] == "succeeded"
        run.observe(f"sibling job {sibling_id} ended {sibling['status']}; job reason {reason}")
    else:
        run.observe(f"the aggregate was not killed at {limit_mib:.0f} MiB: no attempt failed")
    survived = [(p.uid, p.restarts) for p in before] == [(p.uid, p.restarts) for p in after]
    run.conclude(
        "pass" if killed and sibling_ok and survived and status["status"] == "failed" else "fail",
        {
            "no_job_lost": status["status"] in ("succeeded", "failed")
            and (status["status"] == "succeeded" or bool(reason)),
            "no_job_doubled": not ev.succeeded_twice(rows) and survived,
        },
        recovery_s=_first_attempt_s(rows) if reached else None,
    )


def test_aggregate_killed(client: api.Api, events, batches, cluster):
    with Run("aggregate_killed") as run:
        deadline_s = ROOM * run.bound_s + HEAVY_S
        reads.until_rolled_out(AGGREGATE)
        settled = reads.worker_pods(AGGREGATE_POD)
        run.observe(
            f"the aggregate worker's rollout is complete before the job, pods "
            f"{[(p.name, p.restarts) for p in settled]}"
        )
        source = client.upload_source(heavy_result.result_bundle(f"heavy-{time.time_ns()}"))
        document = heavy_result.document(api.template(source, echo_params()))
        job_id = client.submit_one(document, batches())
        running_on = waits.until_attempt_on(job_id, AGGREGATE, deadline_s)
        killed_at = time.time()
        deleted = cluster.delete_pod(AGGREGATE_POD, 0)
        cluster.annotate(f"aggregate_killed: {job_id} the aggregate worker is force deleted")
        run.observe(
            f"job {job_id}: force deleted {[p.name for p in deleted]} while Temporal showed the "
            f"aggregate attempt running on {running_on}"
        )
        status = waits.until_terminal(client, job_id, deadline_s)
        rows = events(job_id)
        failed = ev.failed_attempts(rows, "agg")
        done = ev.finished(rows, "agg")
        summaries = [r for r in status.get("results", []) if r["kind"] == "summary"]
        run.observe(
            f"agg started {ev.started_attempts(rows, 'agg')} time(s), failed "
            f"{[(a.attempt, a.reason[:70]) for a in failed]}, succeeded {len(done)} time(s); "
            f"job ended {status['status']}"
        )
        attempts = [s["producer"]["attempt"] for s in summaries]
        run.observe(f"summaries the job references: {attempts}")
        parsed = bool(summaries) and _parses(summaries[-1]["uri"])
        run.observe(f"the referenced summary is a whole document: {parsed}")
        run.conclude(
            "pass"
            if status["status"] == "succeeded"
            and len(done) == 1
            and ev.started_attempts(rows, "agg") >= 2
            and len(summaries) == 1
            and attempts[0] != "r0a1"
            and parsed
            else "fail",
            {
                "no_job_lost": status["status"] == "succeeded",
                "no_job_doubled": not ev.succeeded_twice(rows),
                "outputs_per_attempt": not ev.shared_result_keys(status) and len(summaries) == 1,
            },
            recovery_s=(done[-1].timestamp() - killed_at) if done else None,
        )


class Lost:
    """What one job that lost an input object showed."""

    def __init__(self):
        self.refetch_once = self.failed_once = False
        self.ended_failed = self.once = self.no_summary = False
        self.typing_s: float | None = None


def _lose_input(client, events, batches, run: Run, label: str, allow_partial: bool) -> Lost:
    """A job whose second chain holds the aggregate back, whose first result is deleted once the
    status lists it and before the aggregate starts."""
    seen = Lost()
    source, _ = waits.fresh_source(client, f"lost-{label}")
    document = jobs.two_chains((source, source), (echo_params(), SLOW), allow_partial=allow_partial)
    # One task at a time places chain a's simulate before chain b's build, so the shared compile
    # cannot hand chain b the simulate slot first and delay the result being deleted.
    document["max_parallel"] = 1
    job_id = client.submit_one(document, batches())
    reference = waits.until_result(client, job_id, "a-sim", DRAIN_S)
    removed = store.remove(reference["uri"], "reaper", "workflow")
    try:
        run.observe(f"{label} job {job_id}: deleted {removed.uri} after a-sim wrote it")
        status = waits.until_terminal(client, job_id, DRAIN_S)
    finally:
        restored = store.restore(removed, "aggregate", reader="workflow")
        run.observe(f"cleanup: the {label} job's object is restored and intact: {restored}")
    rows = events(job_id)
    failed = ev.failed_attempts(rows, "agg")
    seen.failed_once = len(failed) == 1 and ev.started_attempts(rows, "agg") == 1
    reason = failed[0].reason if failed else ""
    seen.refetch_once = "after one more fetch" in reason and "ARTIFACT_LOST" in reason
    seen.ended_failed = status["status"] == "failed" and bool(ev.job_reason(rows))
    seen.once = not ev.succeeded_twice(rows)
    seen.no_summary = not [r for r in status.get("results", []) if r["kind"] == "summary"]
    seen.typing_s = _first_attempt_s(rows) if failed else None
    run.observe(
        f"{label} job ended {status['status']}: {ev.job_reason(rows)}; aggregate started "
        f"{ev.started_attempts(rows, 'agg')} time(s), failed {[a.reason[:150] for a in failed]}"
    )
    return seen


def _summary(status: dict) -> dict:
    found = [r for r in status.get("results", []) if r["kind"] == "summary"]
    return json.loads(store.read_text(found[-1]["uri"], "workflow")) if found else {}


def _parses(uri: str) -> bool:
    try:
        json.loads(store.read_text(uri, "workflow"))
    except (ValueError, OSError):
        return False
    return True


def _agg_s(rows) -> float | None:
    started, done = ev.started_at(rows, "agg", 1), ev.finished(rows, "agg")
    return None if started is None or not done else round((done[-1] - started).total_seconds(), 1)


def _first_attempt_s(rows) -> float | None:
    started = ev.started_at(rows, "agg", 1)
    failed = [a for a in ev.failed_attempts(rows, "agg") if a.attempt == 1]
    if started is None or not failed:
        return None
    return round((failed[0].at - started).total_seconds(), 1)


def _pool_mib() -> int:
    pools = yaml.safe_load((REPO_ROOT / "contracts/temporal/pools.yaml").read_text())["pools"]
    return pools["aggregate"]["memory_mib"]


def _peak_during_aggregate(client: api.Api, job_id: str, pod: reads.Cgroup) -> int:
    """The most memory the aggregate pod held, sampled while the workflow says the aggregate runs
    and until the job ends."""
    peak = 0
    deadline = time.monotonic() + HEAVY_S
    while time.monotonic() < deadline:
        status = client.status(job_id)
        if status["status"] in ("succeeded", "failed", "cancelled"):
            break
        tasks = (status.get("detail") or {}).get("tasks", [])
        if any(t["id"] == "agg" and t["state"] == "running" for t in tasks):
            peak = max(peak, pod.read("memory.current"))
        time.sleep(0.25)
    return peak
