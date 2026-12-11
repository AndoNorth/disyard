"""One small row on real containers, end to end through the CLI of lane N.

Intent: issue N.1's first acceptance criterion: a row's report passes `check.sh --as report` and
states the result, the rate, both peaks and the first limit, and no container outlives the run.
The history-only row starts a Temporal whose dynamic config holds one key.
"""

import json
import subprocess

import pytest
from dsy_characterize.harness.temporal import LABEL
from dsy_characterize.nodesize import __main__ as cli
from dsy_characterize.nodesize import run as nodesize_run
from dsy_characterize.nodesize.rows import by_id

pytestmark = pytest.mark.integration


def containers() -> list[str]:
    out = subprocess.run(
        ["docker", "ps", "-aq", "--filter", f"label={LABEL}"],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return out.stdout.split()


def test_a_small_row_writes_a_report_that_passes_the_contract(
    tmp_path, monkeypatch, check_baseline
):
    monkeypatch.setenv("DSY_CHARACTERIZE_DATA", str(tmp_path / "raw"))
    monkeypatch.setattr(nodesize_run, "TIME_CAP_S", 600.0)
    assert containers() == []

    code = cli.main(["--row", "capped-1g-pg-512m", "--jobs", "300", "--out", str(tmp_path)])

    assert code == 0
    [report_file] = tmp_path.glob("*.json")
    checked = check_baseline(report_file, "report")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    report = json.loads(report_file.read_text())
    [row] = report["rows"]
    assert (row["result"], row["first_limit"]) == ("completed", None)
    assert row["jobs_per_s"] > 0 and row["peak_memory_mib"] > 0 and row["peak_disk_mib"] > 0
    assert report["header"]["point"] == by_id("capped-1g-pg-512m").point
    detail = report_file.with_suffix(".detail.md").read_text()
    assert "Host memory available during the row" in detail
    assert "Host memory available during the row" not in report_file.with_suffix(".md").read_text()
    assert list((tmp_path / "raw").glob("*/samples.json"))
    assert containers() == []
