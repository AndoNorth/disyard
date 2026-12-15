"""The whole-platform row's loop and arithmetic.

Intent: the captain's N.2 scope (DISY-60, `n2-window-row`): one saturating level 0 load on the
soak preset's own slots for 16 hours or 100,000 jobs, whichever ends first; the rest cancelled and
counted `stopped_expected`; the throughput of the last quarter beside the first with host load;
store growth per 10,000 jobs projected to 100,000; a limit ends the run as stopped; a slot count
that moves is an infrastructure abort; and the jobs are compared with the two-slot rate.
"""

import json
from pathlib import Path

import pytest
from dsy_characterize.harness import preflight
from dsy_characterize.nodesize import platform_row as row
from platform_fakes import RATE, Cluster

CHARACTERIZATION = Path(__file__).resolve().parents[4] / "docs/characterization"
GIT = "a" * 40


def run(cluster: Cluster) -> dict:
    return row.run_platform(cluster.ports(), Path("run-folder"), GIT)


def test_a_run_at_the_two_slot_rate_ends_at_the_window_with_the_rest_cancelled():
    cluster = Cluster()
    raw = run(cluster)
    assert raw["window"]["ended_by"] == "window"
    assert raw["window"]["elapsed_s"] == row.WINDOW_S
    assert row.completed(raw) == int(row.WINDOW_S * RATE)
    assert raw["reconcile"]["counts"]["stopped_expected"] == 100
    # The load stops before the cancel, so the cancel is the last word on the jobs it left.
    assert cluster.events.index("load stopped") < cluster.events.index("finished")
    assert cluster.events[0] == "load started"
    assert cluster.finished == [True]


def test_the_run_ends_at_100000_jobs_when_that_comes_before_the_window():
    raw = run(Cluster(rate=100_000 / 10_000))
    assert raw["window"]["ended_by"] == "job_cap"
    assert raw["window"]["elapsed_s"] < row.WINDOW_S / 2


def test_a_limit_ends_the_run_as_stopped_at_the_limit():
    cluster = Cluster()
    cluster.limit_at = 3 * 3600
    raw = run(cluster)
    assert raw["window"]["ended_by"] == "limit"
    assert raw["first_limit"]["component"] == "temporal-history"
    assert raw["first_limit"]["signal"] == "oom_killed"
    assert 3 * 3600 <= raw["window"]["elapsed_s"] < 3 * 3600 + 2 * row.TICK_S


def test_a_slot_count_that_moves_aborts_the_run_as_infrastructure():
    cluster = Cluster()
    ports = cluster.ports()
    reads = iter([dict(cluster.slots)])
    ports.read_slots = lambda: next(reads, {**cluster.slots, "simulate-worker": 1})
    raw = row.run_platform(ports, Path("run-folder"), GIT)
    assert raw["window"]["ended_by"] == "abort"
    assert raw["abort"] == ["slots drifted: simulate-worker had 2 at the start and 1 now"]
    # No wait for jobs a sick cluster may never finish.
    assert cluster.finished == [False]


def test_a_load_that_exits_non_zero_aborts_the_run():
    cluster = Cluster()
    cluster.load_exits_at = 2 * 3600
    raw = run(cluster)
    assert raw["window"]["ended_by"] == "abort"
    assert raw["abort"] == ["load nodesize-platform exited 1"]


def test_a_failed_preflight_refuses_before_any_load_starts():
    cluster = Cluster(findings=[preflight.Finding("disk", "fail", "no room for 100,000 jobs")])
    with pytest.raises(row.Refused, match="disk: no room for 100,000 jobs"):
        run(cluster)
    assert cluster.events == []


def test_a_cluster_with_no_simulate_slot_is_refused():
    cluster = Cluster()
    cluster.slots["simulate-worker"] = 0
    with pytest.raises(row.Refused, match="no simulate slot"):
        run(cluster)


def test_a_reading_that_fails_is_a_note_and_the_run_goes_on():
    cluster = Cluster()
    ports = cluster.ports()

    def broken():
        raise OSError("prometheus unreachable")

    ports.memory_by_pod = broken
    raw = row.run_platform(ports, Path("run-folder"), GIT)
    assert raw["window"]["ended_by"] == "window"
    assert "pod memory at 0 s: OSError: prometheus unreachable" in raw["notes"]


def test_measurements_lead_with_the_jobs_per_second_and_carry_both_ends_of_the_run():
    measurements = row.measure(run(Cluster()))
    by = {m.name: m for m in measurements}
    assert measurements[0].name == "jobs_per_s"
    assert by["jobs_per_s"].p50 == pytest.approx(RATE, rel=1e-4)
    # A constant rate shows no drift between the first and the last quarter.
    assert by["last_vs_first_quarter_pct"].p50 == pytest.approx(0, abs=0.1)
    assert by["quarter_4_host_load_per_cpu"].p50 > by["quarter_1_host_load_per_cpu"].p50
    assert by["memory_mib_temporal_history"].max > 500
    assert by["growth_mib_per_10k_jobs_appdb"].unit == "MiB (estimate)"
    assert "objectstore" in " ".join(by) and "growth_mib_per_10k_jobs_objectstore" in by


def test_quarter_rates_split_the_window_into_four_equal_parts():
    # 10 jobs in the first quarter, 5 in the last, of a 400 s window.
    ended = [10.0 * i for i in range(1, 10)] + [99.0] + [390.0 + i for i in range(5)]
    assert row.quarter_rates(ended, 0.0, 400.0) == [0.1, 0.0, 0.0, 0.05]
    assert row.drift_pct([0.1, 0.0, 0.0, 0.05]) == -50.0


def test_a_job_that_ended_at_the_end_of_the_window_is_in_the_last_quarter():
    assert row.quarter_rates([400.0], 0.0, 400.0) == [0.0, 0.0, 0.0, 0.01]


def test_growth_is_the_fitted_slope_per_10000_jobs_and_a_line_to_100000():
    # 2 MiB per 1,000 jobs from 100 MiB at 0 jobs.
    readings = [(j, 100 + j * 0.002) for j in (0, 3_000, 6_000, 9_000)]
    per_10k, projected = row.growth_per_10k(readings)
    assert per_10k == pytest.approx(20.0)
    assert projected == pytest.approx(100 + 100_000 * 0.002)


def test_a_store_that_shrank_has_its_slope_and_no_projection():
    # Rises 48 MiB, then falls 62 MiB: the least-squares slope is -12,000 / 625,000 MiB per job.
    readings = [(0, 1106.0), (250, 1130.0), (500, 1154.0), (750, 1110.0), (1000, 1092.0)]
    per_10k, projected = row.growth_per_10k(readings)
    assert per_10k == pytest.approx(-192.0)
    assert projected is None


def test_a_report_gives_no_projection_row_for_a_shrinking_store():
    raw = run(Cluster())
    raw["stores_mib"]["temporaldb"] = [[0, 1106.0], [500, 1154.0], [1000, 1092.0]]
    names = [m.name for m in row.measure(raw)]
    assert "growth_mib_per_10k_jobs_temporaldb" in names
    assert "projected_mib_at_100k_jobs_temporaldb" not in names
    assert "projected_mib_at_100k_jobs_appdb" in names


def test_growth_needs_two_readings_at_different_job_counts():
    assert row.growth_per_10k([(5, 10.0)]) is None
    assert row.growth_per_10k([(5, 10.0), (5, 11.0)]) is None


def test_the_gap_is_the_signed_percent_of_the_expected_jobs():
    assert row.gap_pct(7_500, 10_000) == -25.0


def test_the_two_slot_rate_is_the_s2_level_0_saturation_of_a_committed_report():
    rate, source = row.two_slot_rate(CHARACTERIZATION)
    committed = json.loads((CHARACTERIZATION / source).read_text())["measurements"]
    assert source.endswith(".json") and "soak-throughput" in source
    assert rate == next(m["p50"] for m in committed if m["name"] == "s2_l0_saturation_jobs_per_s")


def test_the_newest_of_two_throughput_reports_gives_the_rate(tmp_path):
    for name, p50 in (
        ("2026-12-10-soak-throughput-aaaa1111", 0.2),
        ("2026-12-13-soak-throughput-bbbb2222", 0.3),
    ):
        report = {"measurements": [{"name": "s2_l0_saturation_jobs_per_s", "p50": p50}]}
        (tmp_path / f"{name}.json").write_text(json.dumps(report))
    assert row.two_slot_rate(tmp_path) == (0.3, "2026-12-13-soak-throughput-bbbb2222.json")


def test_a_folder_with_no_throughput_report_has_no_two_slot_rate(tmp_path):
    with pytest.raises(FileNotFoundError):
        row.two_slot_rate(tmp_path)


def test_the_readings_are_kept_in_the_run_folder_before_the_finish_runs(tmp_path):
    cluster = Cluster()
    ports = cluster.ports()

    def finish_fails(clean):
        raise OSError("the cancel's batch read failed")

    ports.finish = finish_fails
    with pytest.raises(OSError, match="batch read failed"):
        row.run_platform(ports, tmp_path / "run", GIT)
    kept = json.loads((tmp_path / "run" / row.READINGS).read_text())
    assert kept["window"]["elapsed_s"] == row.WINDOW_S and kept["samples"]


def test_an_error_in_the_loop_is_an_abort_and_the_finish_still_runs():
    cluster = Cluster()
    ports = cluster.ports()
    ports.abort_requested = lambda: cluster.t >= 3600 and 1 / 0
    raw = row.run_platform(ports, Path("run-folder"), GIT)
    assert raw["window"]["ended_by"] == "abort"
    assert raw["abort"] == ["ZeroDivisionError: division by zero"]
    assert cluster.finished == [False] and "load stopped" in cluster.events


def test_a_store_whose_size_cannot_be_read_is_a_note_and_the_others_are_kept():
    cluster = Cluster()
    raw = run(cluster)
    assert set(raw["stores_mib"]) == {"appdb", "objectstore"}
    assert any(n.startswith("temporaldb size at 0 s: KeyError") for n in raw["notes"])


def test_a_host_sample_on_a_quarter_boundary_belongs_to_the_later_quarter():
    samples = [
        {"t_s": 100.0, "load1": 2.0, "cores": 2, "available_mib": 1000.0},
        {"t_s": 99.0, "load1": 4.0, "cores": 2, "available_mib": 3000.0},
    ]
    first, second, *rest = row.quarter_host(samples, 400.0)
    assert (first["load_per_cpu"], first["available_mib"]) == (2.0, 3000.0)
    assert (second["load_per_cpu"], second["available_mib"]) == (1.0, 1000.0)
    assert rest == [{"load_per_cpu": None, "available_mib": None}] * 2
