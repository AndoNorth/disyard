"""Issue #1045 (P.1): the report of a point passes contracts/baseline/check.sh, carries its repeats,
shows burst-2k's 1.12 s per job beside the measured figure and says schedule-to-start per task is
not a series. The Markdown the publish step writes passes scripts/check-characterization.sh as
written, with no re-render."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from dsy_characterize.model import Report
from dsy_characterize.points import publish
from dsy_characterize.points.sweeps import (
    measure_latency,
    measure_throughput,
    sweep_latency,
    sweep_throughput,
)
from dsy_characterize.report import check
from dsy_characterize.report.layout import RunFolder
from dsy_characterize.report.runner import summarize_point
from fakes import Cluster, fetch

PREFLIGHT = {
    "host": {
        "cpu_model": "Test CPU",
        "cores": 8,
        "ram_mib": 19968,
        "kernel": "6.6.0-microsoft",
        "wsl": True,
    },
    "cache_state": "cold",
    "quiet_check": {"passed": True, "findings": []},
    "findings": [],
}


def runs_of(tmp_path: Path, point: str, sweep, measure, repeats: int):
    folders = []
    for n in range(1, repeats + 1):
        folder = RunFolder(tmp_path, f"{point}-20261208t100000z-{n}").create()
        ctx = SimpleNamespace(data_dir=folder.path, preset="soak", repeats=repeats)
        raw = sweep(ctx, Cluster().live(), fetch)
        folder.write_json("raw.json", raw)
        folder.write_json("measurements.json", measure(raw))
        folder.write_json("preflight.json", PREFLIGHT)
        folder.write_json(
            "window.json", {"point": point, "start": 1796000000.0, "end": 1796003600.0}
        )
        folder.write_json("environment.json", {"flags": []})
        folders.append(folder)
    summary = RunFolder(tmp_path, f"{point}-20261208t100000z-summary")
    summarize_point(summary, folders)
    return summary.path


def publish_point(tmp_path, point, sweep, measure):
    """Runs the publish step as `python -m dsy_characterize.points.publish` does; returns the
    report it wrote, the text of its `.detail.md`, its exit code and its output folder."""
    summary = runs_of(tmp_path, point, sweep, measure, 3)
    out = tmp_path / "out"
    out.mkdir()
    code = publish.main([str(summary), str(out)])
    (target,) = out.glob("*.json")
    report = Report.model_validate(json.loads(target.read_text()))
    return report, target.with_suffix(".detail.md").read_text(), code, out


def test_the_throughput_report_passes_the_baseline_check_with_three_repeats(tmp_path):
    report, text, code, _ = publish_point(
        tmp_path, "throughput", sweep_throughput_quiet, measure_throughput
    )
    assert code == 0
    assert report.repeats.runs == 3 and "single_run" not in report.flags
    assert report.header.config.slots == {"compile": 1, "simulate_low": 1, "simulate_high": 2}
    assert "1.12 s per job by burst-2k" in text
    # Baseline contract v2: the header carries the preset's node shape, its file hash and the load.
    header = report.header
    simulate = next(n for n in header.nodes if n.role == "simulate")
    assert (simulate.count, simulate.cpus, simulate.memory_mib) == (2, 0.5, 1024)
    assert len(header.nodes) == 6 and len(header.preset_hash) == 64
    assert (header.load.mode, header.load.profile) == ("fixed", "characterize-throughput")
    assert header.load.hash == header.scenario.hash


def test_the_throughput_detail_gives_the_peak_of_each_part_per_slot_count(tmp_path):
    # The fake Prometheus answers every series with 1 then 2, so each part peaks at 2.
    _, text, _, _ = publish_point(
        tmp_path, "throughput", sweep_throughput_quiet, measure_throughput
    )
    assert "## Where CPU and memory go" in text
    assert "| 2 | 1 | aggregate pod | 1.500 | 2.000 | 2 |" in text
    assert "| 1 | 0 | every node's root cgroup | 1.500 | 2.000 | 2 |" in text


def test_the_latency_report_passes_the_baseline_check_and_says_what_is_not_a_series(tmp_path):
    _, text, code, _ = publish_point(tmp_path, "latency", sweep_latency, measure_latency)
    assert code == 0
    assert "Schedule-to-start per task is not a series" in text


@pytest.mark.parametrize("point", ["throughput", "latency"])
def test_a_published_point_report_passes_the_committed_report_check_as_written(
    tmp_path, capsys, point
):
    sweep, measure = {
        "throughput": (sweep_throughput_quiet, measure_throughput),
        "latency": (sweep_latency, measure_latency),
    }[point]
    report, _, _, out = publish_point(tmp_path, point, sweep, measure)
    capsys.readouterr()
    name = f"{report.header.date}-soak-{point}-{report.header.git_sha[:8]}"
    assert check.main([str(out)]) == 0
    assert capsys.readouterr().out == f"ok {name}.json\n1 report(s) checked\n"


def test_a_point_report_names_its_host_class_as_the_rows_of_baselines_md_do(tmp_path):
    """A `baselines.md` row is copied from a report's header and the soak runner looks it up, so
    the report writes the one host class format: platform, cores, then RAM in whole GiB."""
    report, text, _, _ = publish_point(tmp_path, "latency", sweep_latency, measure_latency)
    # PREFLIGHT's 19,968 MiB is 19.5 GiB, which rounds to 20.
    assert report.header.host_class == "wsl-8c-20g"
    assert "on host class `wsl-8c-20g`" in text


def sweep_throughput_quiet(ctx, live, fetch):
    return sweep_throughput(ctx, live, fetch, announce=lambda line: None)
