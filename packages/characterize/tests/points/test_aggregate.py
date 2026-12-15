"""Issue #1046 (P.2): the aggregate point runs one aggregate-only job at each result count, times
100,000 compile cache lookups, stops at the first limit of the aggregate pool naming it, leaves the
larger sizes `not_run`, and states from the 100,000-result job whether an automatic aggregate
trigger is needed."""

from types import SimpleNamespace

import pytest
from dsy_characterize.points import aggregate as aggregate_point
from dsy_characterize.points.aggregate import (
    LOOKUPS,
    READ_100K_S,
    SIZES,
    SIZES_ENV,
    Fixtures,
    classify,
    decided_job_s,
    invariants,
    measure_aggregate,
    rows,
    sizes_to_run,
    sweep_aggregate,
    trigger_line,
)
from dsy_characterize.points.live import StepFailed
from fakes import Cluster, fetch
from test_publish import publish_point

PUT_S_PER_OBJECT = 0.002
JOB_S = {1_000: 12.0, 10_000: 70.0, 100_000: 400.0}
# The soak run's 100,000-result job, which the worker stopped as `aggregate_timeout`.
DEADLINE_JOB_S = {**JOB_S, 100_000: 690.0}


class AggregateCluster(Cluster):
    def __init__(self, killed_at=None, timed_out_at=None):
        super().__init__()
        self.killed_at = killed_at
        self.timed_out_at = timed_out_at
        self.current = 0

    def live(self):
        live = super().live()
        live.deployment_facts = lambda d: {"limits": {"memory": "1Gi"}}
        live.instant = self.instant
        return live

    def instant(self, expr):
        value = {
            "container_memory_working_set_bytes": 300 + self.current / 1000,
            "dsy_worker_aggregate_rows_total": 3.0 * self.current,
            "dsy_worker_aggregate_inputs_total": float(self.current),
            "kube_pod_container_status_restarts_total": 1.0
            if self.current == self.killed_at
            else 0.0,
            "dsy_worker_tasks_total": 1.0 if self.current == self.timed_out_at else 0.0,
        }
        name = next(k for k in value if k in expr)
        return [{"metric": {}, "value": [0, str(value[name])]}]


def fixtures(cluster, failing=None, job_s=JOB_S):
    def put(count, tenant):
        cluster.current = count
        return [{"task": f"simulate-{i}"} for i in range(count)], count * PUT_S_PER_OBJECT

    def aggregate(entries, tenant, key):
        status = "failed" if len(entries) == failing else "succeeded"
        return {"status": status, "index_build_s": len(entries) / 1e5, "job_s": job_s[len(entries)]}

    return Fixtures(put_results=put, lookups=lambda n: n * 1.8e-5, aggregate=aggregate)


def sweep(tmp_path, cluster, sizes=SIZES, failing=None, job_s=JOB_S):
    folder = tmp_path / "aggregate-20261213t000000z-1"
    folder.mkdir(parents=True)
    ctx = SimpleNamespace(data_dir=folder, preset="soak", repeats=1)
    return sweep_aggregate(
        ctx,
        cluster.live(),
        fetch,
        fixtures(cluster, failing, job_s),
        announce=lambda s: None,
        sizes=sizes,
    )


def test_every_size_runs_and_reports_its_duration_memory_and_rows(tmp_path):
    raw = sweep(tmp_path, AggregateCluster())
    by_name = {m.name: m for m in measure_aggregate(raw)}
    assert [s["results"] for s in raw["steps"]] == list(SIZES)
    assert by_name["n10000_aggregate_job_s"].p50 == JOB_S[10_000]
    assert by_name["n100000_put_s_per_object"].p50 == pytest.approx(PUT_S_PER_OBJECT)
    assert by_name["n1000_peak_memory_mib"].p50 == pytest.approx(301.0)
    assert by_name["n1000_rows_per_result"].p50 == pytest.approx(3.0)
    assert by_name["cache_lookup_s"].p50 == pytest.approx(1.8e-5)
    assert raw["lookups"] == LOOKUPS == 100_000


def test_a_limit_stops_the_sweep_names_it_and_leaves_the_rest_not_run(tmp_path):
    raw = sweep(tmp_path, AggregateCluster(killed_at=10_000))
    assert [s["results"] for s in raw["steps"]] == [1_000, 10_000]
    assert raw["steps"][1]["limit"] == {"component": "aggregate", "signal": "oom_killed"}
    assert raw["not_run"] == [
        {"results": 100_000, "reason": "stopped at the 10000-result case: aggregate oom_killed"}
    ]
    stopped = [r for r in rows(raw, []) if r.result == "stopped"]
    assert [r.first_limit.signal for r in stopped] == ["oom_killed"]
    assert invariants(raw).no_job_lost


def test_a_job_that_fails_with_no_oom_kill_or_deadline_is_a_failure_of_the_point(tmp_path):
    with pytest.raises(StepFailed, match="ended failed"):
        sweep(tmp_path, AggregateCluster(), failing=1_000)
    assert classify({"status": "succeeded"}, oom=False, past_deadline=False) is None


def test_a_job_stopped_at_the_pool_deadline_is_the_first_limit_and_the_report_is_written(
    tmp_path,
):
    """On soak the 100,000-result job ended `aggregate_timeout` after 690 s and the point raised,
    so no report was written. A job the worker stopped at the pool's deadline is a limit."""
    cluster = AggregateCluster(timed_out_at=100_000)

    def run(ctx, live, fetch):
        return sweep_aggregate(
            ctx,
            cluster.live(),
            fetch,
            fixtures(cluster, failing=100_000, job_s=DEADLINE_JOB_S),
            announce=lambda s: None,
            sizes=SIZES,
        )

    report, text, code, _ = publish_point(tmp_path, "aggregate", run, measure_aggregate)
    assert code == 0
    assert report.kind == "baseline" and report.invariants.no_job_lost
    last = next(r for r in report.rows if r.variant == "aggregate over 100,000 results")
    assert last.result == "stopped"
    assert (last.first_limit.component, last.first_limit.signal) == (
        "aggregate",
        "deadline_exceeded",
    )
    by_name = {m.name: m for m in report.measurements}
    assert by_name["n100000_aggregate_job_s"].p50 == 690.0
    assert by_name["n100000_put_s_per_object"].p50 == pytest.approx(PUT_S_PER_OBJECT)
    assert "| 100,000 |" in text and "| aggregate deadline_exceeded |" in text
    assert (
        "not decided, the 100,000-result job stopped at aggregate deadline_exceeded after 690.0 s"
        in text
    )


def test_a_result_fixture_is_a_document_the_aggregate_pool_parses():
    from io import BytesIO

    from dsy_kernel.format import check_document
    from dsy_kernel.writer import KINDS

    check_document(BytesIO(aggregate_point.result_document(7)), KINDS)


def test_a_selected_subset_records_the_other_sizes_as_not_run(tmp_path):
    raw = sweep(tmp_path, AggregateCluster(), sizes=(1_000,))
    assert [n["results"] for n in raw["not_run"]] == [10_000, 100_000]
    assert all(SIZES_ENV in n["reason"] for n in raw["not_run"])
    assert [r.result for r in rows(raw, [])] == ["completed", "not_run", "not_run"]


def test_the_sizes_come_from_the_environment_and_unknown_sizes_are_refused():
    assert sizes_to_run({}) == SIZES
    assert sizes_to_run({SIZES_ENV: "1000, 100000"}) == (1_000, 100_000)
    with pytest.raises(StepFailed):
        sizes_to_run({SIZES_ENV: "5000"})


def test_the_trigger_line_compares_the_100k_job_with_the_read_of_100k_jobs(tmp_path):
    raw = sweep(tmp_path, AggregateCluster())
    assert decided_job_s(raw) == JOB_S[100_000]
    assert decided_job_s(sweep(tmp_path / "x", AggregateCluster(killed_at=100_000))) is None
    assert "needed" in trigger_line(400.0) and "above the 158.6 s" in trigger_line(400.0)
    assert "not needed" in trigger_line(READ_100K_S - 1)
    assert "not decided" in trigger_line(None)


def test_the_detail_account_names_the_limit_and_the_trigger_verdict(tmp_path):
    from dsy_characterize.points.aggregate import detail

    raw = sweep(tmp_path, AggregateCluster(killed_at=10_000))
    text = "\n".join(detail(None, raw))
    assert "aggregate oom_killed" in text
    assert "Not run at 100,000 results: stopped at the 10000-result case" in text
    assert "not decided" in text
