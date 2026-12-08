"""The rows of lane N, issue N.1 (spec section 4): spike S3b's five configurations and a sixth
with Postgres below 1 GiB, one run each, and two optional rows.

Intent: the issue's scope. The history-only row keeps one cache key; a row with default keys keeps
none; a row the host cannot run or whose stack does not start is recorded as `not_run` with its
reason and passes the report contract.
"""

import json

import pytest
from dsy_characterize.nodesize import run as nodesize_run
from dsy_characterize.nodesize.rows import ROWS, by_id, chart_keys, required
from dsy_characterize.nodesize.run import host_report_base, need_mib, not_run


def test_six_required_rows_and_two_optional_ones_with_distinct_variants():
    assert [r.id for r in required()] == [
        "default-2g",
        "default-3g",
        "history-cap-2g",
        "capped-2g",
        "capped-1g",
        "capped-1g-pg-512m",
    ]
    assert [r.id for r in ROWS if r.optional] == ["capped-2g-2cpu", "default-4g"]
    assert len({r.variant for r in ROWS}) == len(ROWS)
    assert len({r.point for r in ROWS}) == len(ROWS)


def test_the_sixth_row_has_postgres_below_one_gib_and_the_default_row_at_two_gib():
    assert by_id("capped-1g-pg-512m").limits.postgres_mib < 1024
    default = by_id("default-2g").limits
    assert (default.temporal_mib, default.capped_caches) == (2048, False)


def test_the_history_only_row_keeps_one_key_of_the_chart(monkeypatch):
    from dsy_characterize.harness import temporal

    spec = by_id("history-cap-2g")
    with chart_keys(spec):
        kept = temporal.chart_settings()["dynamic_config"]
    assert list(kept) == ["history.hostLevelCacheMaxSize"]
    assert set(temporal.chart_settings()["dynamic_config"]) == {
        "history.hostLevelCacheMaxSize",
        "history.eventsCacheMaxSizeBytes",
    }


def test_a_row_the_host_cannot_run_is_not_run_with_its_reason(
    monkeypatch, tmp_path, check_baseline
):
    spec = by_id("default-3g")
    monkeypatch.setattr(nodesize_run, "available_mib", lambda: 1000.0)

    outcome = nodesize_run.run(spec)

    row = outcome.report.rows[0]
    assert (row.result, row.first_limit) == ("not_run", None)
    assert "1000 MiB available" in row.reason
    assert str(need_mib(spec)) in row.reason
    path = tmp_path / "r.json"
    path.write_text(json.dumps(outcome.report.to_json_data()))
    checked = check_baseline(path, "report")
    assert checked.returncode == 0, checked.stdout + checked.stderr


def test_a_stack_that_does_not_start_is_not_run(monkeypatch):
    from contextlib import contextmanager

    from dsy_characterize.harness.temporal import StackError

    @contextmanager
    def broken(_limits):
        raise StackError("postgres was not ready after 120 s")
        yield

    monkeypatch.setattr(nodesize_run, "stack", broken)
    monkeypatch.setattr(nodesize_run, "available_mib", lambda: 100_000.0)

    outcome = nodesize_run.run(by_id("capped-2g"))

    assert outcome.report.rows[0].result == "not_run"
    assert "postgres was not ready" in outcome.report.rows[0].reason


def test_not_run_reports_of_two_rows_have_their_own_ids():
    a = not_run(by_id("default-4g"), "reason", host_report_base(by_id("default-4g")))
    b = not_run(by_id("capped-2g-2cpu"), "reason", host_report_base(by_id("capped-2g-2cpu")))
    assert a.header.run_id != b.header.run_id
    assert a.header.point == "nodesize-default-4g"


@pytest.mark.parametrize("row", [r.id for r in ROWS])
def test_every_row_fits_the_host_budget_of_the_lane(row):
    assert need_mib(by_id(row)) <= 18 * 1024
