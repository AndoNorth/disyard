"""Issue #1045 (P.1): the report of a point passes contracts/baseline/check.sh, carries its repeats,
shows burst-2k's 1.12 s per job beside the measured figure and says schedule-to-start per task is
not a series."""

import json
from pathlib import Path
from types import SimpleNamespace

from dsy_characterize.points import publish
from dsy_characterize.points.sweeps import (
    measure_latency,
    measure_throughput,
    sweep_latency,
    sweep_throughput,
)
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


def publish_point(tmp_path, point, sweep, measure, check_baseline):
    summary = runs_of(tmp_path, point, sweep, measure, 3)
    out = tmp_path / "out"
    out.mkdir()
    report, raw = publish.build(summary, tmp_path)
    target = out / "report.json"
    target.write_text(json.dumps(report.to_json_data(), indent=2))
    return report, publish.render(report, raw), check_baseline(target, "report")


def test_the_throughput_report_passes_the_baseline_check_with_three_repeats(
    tmp_path, check_baseline
):
    report, text, checked = publish_point(
        tmp_path, "throughput", sweep_throughput_quiet, measure_throughput, check_baseline
    )
    assert (checked.returncode, checked.stderr) == (0, "")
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


def test_the_latency_report_passes_the_baseline_check_and_says_what_is_not_a_series(
    tmp_path, check_baseline
):
    _, text, checked = publish_point(
        tmp_path, "latency", sweep_latency, measure_latency, check_baseline
    )
    assert (checked.returncode, checked.stderr) == (0, "")
    assert "Schedule-to-start per task is not a series" in text


def test_a_point_report_names_its_host_class_as_the_rows_of_baselines_md_do(
    tmp_path, check_baseline
):
    """A `baselines.md` row is copied from a report's header and the soak runner looks it up, so
    the report writes the one host class format: platform, cores, then RAM in whole GiB."""
    report, text, _ = publish_point(
        tmp_path, "latency", sweep_latency, measure_latency, check_baseline
    )
    # PREFLIGHT's 19,968 MiB is 19.5 GiB, which rounds to 20.
    assert report.header.host_class == "wsl-8c-20g"
    assert "on host class `wsl-8c-20g`" in text


def sweep_throughput_quiet(ctx, live, fetch):
    return sweep_throughput(ctx, live, fetch, announce=lambda line: None)
