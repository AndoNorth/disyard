"""`scripts/check-characterization.sh` on a folder of committed reports.

Intent: a committed Markdown that differs from the render of its JSON fails
the check, and so does a report the baseline loader refuses or a name its header does not give.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from dsy_characterize.report.render import render, report_name

ROOT = Path(__file__).resolve().parents[4]


def check(folder: Path) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if not k.startswith("DSY_")}
    return subprocess.run(
        [shutil.which("bash"), "scripts/check-characterization.sh", str(folder)],
        cwd=ROOT, capture_output=True, text=True, env=env, timeout=120,
    )  # fmt: skip


@pytest.fixture
def committed(tmp_path, baseline, vectors):
    """A folder holding one report as the run that measured it commits it."""
    name = report_name(baseline)
    (tmp_path / f"{name}.json").write_text(
        (vectors / "valid/baseline-three-repeats.json").read_text()
    )
    (tmp_path / f"{name}.md").write_text(render(baseline))
    return tmp_path, name


def test_a_report_with_its_own_render_passes(committed):
    folder, name = committed
    done = check(folder)
    assert (done.returncode, done.stdout) == (0, f"ok {name}.json\n1 report(s) checked\n")


def test_a_hand_edited_markdown_fails(committed):
    folder, name = committed
    md = folder / f"{name}.md"
    md.write_text(md.read_text().replace("| 9.8 |", "| 9.0 |", 1))
    done = check(folder)
    assert done.returncode == 1
    assert f"{name}.md is not the render of {name}.json" in done.stderr


def test_a_folder_that_does_not_exist_is_refused(tmp_path):
    done = check(tmp_path / "nowhere")
    assert done.returncode == 2 and "not a folder" in done.stderr


def test_a_report_with_no_date_in_its_name_is_not_skipped(committed):
    folder, name = committed
    for suffix in (".json", ".md"):
        (folder / f"{name}{suffix}").rename(folder / f"throughput{suffix}")
    done = check(folder)
    assert done.returncode == 1 and f"its header names it {name}" in done.stderr


def test_a_missing_markdown_fails(committed):
    folder, name = committed
    (folder / f"{name}.md").unlink()
    done = check(folder)
    assert done.returncode == 1 and f"{name}.md is missing" in done.stderr
    assert f"render {folder / name}.json" in done.stderr


def test_a_json_the_loader_refuses_fails(committed):
    folder, name = committed
    path = folder / f"{name}.json"
    broken = json.loads(path.read_text())
    broken["repeats"]["noisy"] = True
    path.write_text(json.dumps(broken))
    done = check(folder)
    assert done.returncode == 1 and "noisy-flag-mismatch" in done.stderr


def test_a_name_its_header_does_not_give_fails(committed):
    folder, name = committed
    for suffix in (".json", ".md"):
        (folder / f"{name}{suffix}").rename(folder / f"2026-12-05-soak-throughput-deadbeef{suffix}")
    done = check(folder)
    assert done.returncode == 1 and f"its header names it {name}" in done.stderr


def test_the_recipe_runs_the_check_form_with_no_cluster(committed):
    folder, name = committed
    done = subprocess.run(
        [shutil.which("bash"), "scripts/characterize.sh", "check", str(folder)],
        cwd=ROOT, capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    assert (done.returncode, done.stdout.splitlines()[0]) == (0, f"ok {name}.json")


def test_the_render_form_writes_the_markdown_the_check_accepts(tmp_path, baseline, vectors):
    name = report_name(baseline)
    (tmp_path / f"{name}.json").write_text(
        (vectors / "valid/baseline-three-repeats.json").read_text()
    )
    done = subprocess.run(
        [shutil.which("bash"), "scripts/characterize.sh", "render", str(tmp_path / f"{name}.json")],
        cwd=ROOT, capture_output=True, text=True, timeout=120,
    )  # fmt: skip
    assert done.returncode == 0 and check(tmp_path).returncode == 0


# `just soak run` refuses to start without a `baselines.md` row for its preset and host class
# (spec section 0.2: a first accepted baseline comes before the soak), so the check holds each row
# to committed baselines of that same preset and host class.
def table(folder: Path, *rows: str) -> None:
    (folder / "baselines.md").write_text(
        "# Accepted baselines\n\n| Preset | Host class | Reports |\n| --- | --- | --- |\n"
        + "".join(f"{row}\n" for row in rows)
    )


def test_a_row_linking_its_committed_baseline_passes(committed):
    folder, name = committed
    table(folder, f"| soak | wsl-8c-19g | [throughput]({name}.md) |")
    done = check(folder)
    assert (done.returncode, done.stdout, done.stderr) == (
        0,
        f"ok {name}.json\nok baselines.md\n1 report(s) checked\n",
        "",
    )


def test_a_row_for_another_host_class_than_its_report_fails(committed):
    folder, name = committed
    table(folder, f"| soak | wsl-8c-23g | [throughput]({name}.md) |")
    done = check(folder)
    assert done.returncode == 1
    assert (
        f"baselines.md: row soak wsl-8c-23g: {name}.json measured soak on wsl-8c-19g" in done.stderr
    )


def test_a_row_linking_a_report_that_is_not_committed_fails(committed):
    folder, name = committed
    table(folder, "| soak | wsl-8c-19g | [latency](2026-12-05-soak-latency-80761b68.md) |")
    done = check(folder)
    assert done.returncode == 1
    assert (
        "row soak wsl-8c-19g: 2026-12-05-soak-latency-80761b68.json is not a committed report"
        in done.stderr
    )


def test_a_row_linking_a_failure_report_fails(tmp_path, load_report, vectors):
    failure = load_report("valid/failure-lost-job.json")
    name = report_name(failure)
    (tmp_path / f"{name}.json").write_text((vectors / "valid/failure-lost-job.json").read_text())
    (tmp_path / f"{name}.md").write_text(render(failure))
    table(tmp_path, f"| soak | wsl-8c-19g | [throughput]({name}.md) |")
    done = check(tmp_path)
    assert done.returncode == 1
    assert f"row soak wsl-8c-19g: {name}.json is a failure report" in done.stderr


def test_a_row_the_soak_runner_does_not_read_fails(committed):
    folder, name = committed
    table(folder, f"| `soak` | wsl-8c-19g | [throughput]({name}.md) |")
    done = check(folder)
    assert done.returncode == 1
    assert "row `soak` wsl-8c-19g: `just soak run` does not read it" in done.stderr


def test_a_second_row_for_the_same_preset_and_host_class_fails(committed):
    folder, name = committed
    row = f"| soak | wsl-8c-19g | [throughput]({name}.md) |"
    table(folder, row, row)
    done = check(folder)
    assert done.returncode == 1
    assert "row soak wsl-8c-19g: a second row for this preset and host class" in done.stderr
