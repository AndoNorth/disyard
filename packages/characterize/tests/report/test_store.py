"""The previous baseline is the latest dated one of the same preset, point and host class, and a
written report is a pair that `scripts/check-characterization.sh` accepts."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from dsy_characterize.report.render import report_name
from dsy_characterize.report.store import ReportExists, previous_baseline, write_report

ROOT = Path(__file__).resolve().parents[4]


def dated(report, date: str, run_id: str, p50: float | None = None):
    header = report.header.model_copy(update={"date": date, "run_id": run_id})
    update = {"header": header, "comparison": None}
    if p50 is not None:
        first = report.measurements[0]
        update["measurements"] = [
            first.model_copy(update={"p50": p50, "min": min(first.min, p50)}),
            *report.measurements[1:],
        ]
    return report.model_copy(update=update)


def put(folder: Path, report) -> None:
    (folder / f"{report_name(report)}.json").write_text(json.dumps(report.to_json_data()))


def test_the_latest_dated_baseline_is_the_previous_one(tmp_path, baseline):
    put(tmp_path, dated(baseline, "2026-11-01", "2026-11-01-soak-80761b68-throughput"))
    put(tmp_path, dated(baseline, "2026-11-20", "2026-11-20-soak-80761b68-throughput"))
    current = dated(baseline, "2026-12-05", "2026-12-05-soak-80761b68-throughput")
    assert previous_baseline(tmp_path, current).header.date == "2026-11-20"


def test_another_host_class_and_a_rehearsal_are_not_previous(tmp_path, baseline):
    other = dated(baseline, "2026-11-20", "2026-11-20-soak-80761b68-throughput")
    put(
        tmp_path,
        other.model_copy(
            update={"header": other.header.model_copy(update={"host_class": "mac-10c-32g"})}
        ),
    )
    rehearsal = dated(baseline, "2026-11-21", "2026-11-21-soak-80761b68-throughput")
    header = rehearsal.header.model_copy(update={"rehearsal": True})
    put(tmp_path, rehearsal.model_copy(update={"kind": "rehearsal", "header": header}))
    assert previous_baseline(tmp_path, baseline) is None


def test_a_written_report_compares_with_the_previous_and_passes_the_check(tmp_path, baseline):
    first = baseline.measurements[0]
    write_report(
        tmp_path,
        dated(baseline, "2026-11-20", "2026-11-20-soak-80761b68-throughput", p50=first.p50),
    )
    new = dated(baseline, "2026-12-05", "2026-12-05-soak-80761b68-throughput", p50=first.p50 * 1.08)
    path = write_report(tmp_path, new)
    written = json.loads(path.read_text())
    assert written["comparison"]["against"]["run_id"] == "2026-11-20-soak-80761b68-throughput"
    assert written["comparison"]["deltas"][0] == {"name": first.name, "delta_pct": 8.0}
    env = {k: v for k, v in os.environ.items() if not k.startswith("DSY_")}
    done = subprocess.run(
        [shutil.which("bash"), "scripts/check-characterization.sh", str(tmp_path)],
        cwd=ROOT, capture_output=True, text=True, env=env, timeout=120,
    )  # fmt: skip
    assert (done.returncode, done.stderr) == (0, "")


def test_a_first_report_has_no_comparison(tmp_path, baseline):
    path = write_report(
        tmp_path, dated(baseline, "2026-12-05", "2026-12-05-soak-80761b68-throughput")
    )
    assert json.loads(path.read_text())["comparison"] is None


def test_a_rerun_with_the_name_of_a_committed_report_does_not_replace_it(tmp_path, baseline):
    path = write_report(tmp_path, baseline)
    before = (path.read_text(), path.with_suffix(".md").read_text())
    rerun = dated(baseline, baseline.header.date, "2026-12-05-soak-80761b68-rerun", p50=1.0)
    with pytest.raises(ReportExists, match=baseline.header.run_id):
        write_report(tmp_path, rerun)
    assert (path.read_text(), path.with_suffix(".md").read_text()) == before
    write_report(tmp_path, baseline)
