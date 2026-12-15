"""The whole-platform row's report, from the raw data a run leaves.

Intent: the captain's N.2 scope (DISY-60, `n2-window-row`): the report records jobs completed, jobs
per second, the peak memory and disk of each long-lived component, each store's growth per 10,000
jobs projected to 100,000 and marked estimate, `first_limit` or none, the slot counts, the flags,
the last quarter beside the first with host load, and a reconcile with no lost, duplicated or
unknown job; the jobs are compared with 16 h times the two-slot rate and a gap over 25 percent is
explained; a run that aborted as infrastructure is no row.
"""

import json

import pytest
from dsy_characterize.model import Report
from dsy_characterize.nodesize import platform_report as report
from dsy_characterize.nodesize import platform_row as row
from dsy_characterize.report.layout import RunFolder
from dsy_characterize.report.runner import summarize_point
from platform_fakes import HOST, RATE, Cluster

GIT = "b" * 40


def leave(tmp_path, cluster: Cluster, ended_by_flags=("single_run",)):
    """The folders a run of the point leaves, and its summary."""
    raw = row.run_platform(cluster.ports(), tmp_path, GIT)
    folder = RunFolder(tmp_path, "nodesize-platform-20261214t000000z-1").create()
    folder.write_json("raw.json", raw)
    folder.write_json("window.json", {"point": row.POINT, "start": 1_797_200_000.0, "end": 1.0})
    folder.write_json(
        "preflight.json",
        {
            "host": HOST,
            "cache_state": "warm",
            "quiet_check": {"passed": True, "findings": []},
            "findings": [],
        },
    )
    folder.write_json("measurements.json", row.measure(raw))
    folder.write_json("environment.json", {"flags": ["shared_daemon"]})
    summary = RunFolder(tmp_path, "nodesize-platform-20261214t000000z-summary")
    summarize_point(summary, [folder])
    return summary.path


def test_a_window_run_is_a_baseline_report_that_passes_the_contract(tmp_path, check_baseline):
    summary = leave(tmp_path, Cluster())
    built, raw, gap = report.build(summary, tmp_path, None)
    target = tmp_path / "report.json"
    target.write_text(json.dumps(built.to_json_data()))

    checked = check_baseline(target, "report")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert Report.model_validate_json(target.read_text()).kind == "baseline"
    [only] = built.rows
    assert (only.result, only.first_limit, only.peak_disk_mib) == (
        "completed",
        None,
        900 + 0.01 * row.WINDOW_S,
    )
    assert only.variant == "whole platform on soak, 2 simulate slots, 16 h at full load"
    assert built.header.config.slots == {"compile": 1, "simulate": 2, "aggregate": 1}
    assert built.flags == ["shared_daemon", "single_run"]
    assert built.invariants.no_job_lost and built.invariants.no_job_doubled
    # The fake drains at the two-slot rate, so the gap is under a tenth of a percent.
    assert abs(gap["gap_pct"]) < 0.1


def test_a_limit_is_a_stopped_row_that_names_it_and_counts_the_cancelled_jobs(
    tmp_path, check_baseline
):
    cluster = Cluster()
    cluster.limit_at = 6 * 3600
    summary = leave(tmp_path, cluster)
    # Reached at 6 h, the run holds 37.5 percent of the 16 h of jobs, so it needs a reason.
    built, raw, _ = report.build(summary, tmp_path, "the row stopped at its first limit")
    target = tmp_path / "report.json"
    target.write_text(json.dumps(built.to_json_data()))

    assert check_baseline(target, "report").returncode == 0
    [only] = built.rows
    assert only.result == "stopped"
    assert (only.first_limit.component, only.first_limit.signal) == (
        "temporal-history",
        "oom_killed",
    )
    assert "stopped_expected: 100" in only.reason


def test_a_gap_over_25_percent_is_refused_until_it_is_explained(tmp_path):
    summary = leave(tmp_path, Cluster(rate=RATE * 0.6))
    with pytest.raises(report.Unexplained, match=r"-40\.0%, over 25%: pass --explain"):
        report.build(summary, tmp_path, None)
    built, raw, gap = report.build(summary, tmp_path, "the aggregate slot idled")
    detail = report.render_detail(built, raw, gap)
    assert "Why the gap is over 25%: the aggregate slot idled" in detail


def test_a_run_that_aborted_as_infrastructure_makes_no_report(tmp_path):
    cluster = Cluster()
    cluster.abort_at = (2 * 3600, ["host out of memory: 900 MiB available"])
    summary = leave(tmp_path, cluster)
    with pytest.raises(report.Aborted, match="host out of memory: 900 MiB available"):
        report.build(summary, tmp_path, None)


def test_the_detail_puts_the_last_quarter_beside_the_first_and_marks_the_projection(tmp_path):
    summary = leave(tmp_path, Cluster())
    built, raw, gap = report.build(summary, tmp_path, None)
    detail = report.render_detail(built, raw, gap)
    assert "| 1 | 0.2742 |" in detail and "| 4 | 0.2742 |" in detail
    assert "(estimate)" in detail and "MiB at 100,000 jobs" in detail
    assert f"{gap['expected']:,.0f} jobs [estimate]" in detail
    assert "stopped_expected" in detail


def test_the_detail_names_the_classes_that_fail_a_row_and_titles_an_explanation_by_the_gap(
    tmp_path,
):
    summary = leave(tmp_path, Cluster())
    built, raw, gap = report.build(summary, tmp_path, "a quiet host")
    detail = report.render_detail(built, raw, gap)
    assert "lost 0, duplicated 0, unknown 0 (any of these above zero fails the row)" in detail
    assert "each of them zero" not in detail
    assert "Note on the gap: a quiet host" in detail and "Why the gap is over" not in detail
