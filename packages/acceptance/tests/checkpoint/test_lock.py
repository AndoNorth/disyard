"""A pytest run of the checkpoint scenarios outside `just checkpoint-e2e` must not put work on the
live cluster: without the cluster lock the recipe holds, no scenario starts, and under it each does.
Runs without a cluster."""

import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from dsy_acceptance.checkpoint.select import select

ROOT = Path(__file__).resolve().parents[4]

# A plugin of the inner run that logs each test that reaches its call and runs nothing of it, so
# a scenario that would have started touches no cluster.
STARTED = """
import os

import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem):
    with open(os.environ["STARTED_LOG"], "a") as log:
        log.write(pyfuncitem.name + "\\n")
    return True
"""


def run_scenarios(tmp_path: Path, env: dict) -> tuple[list[str], dict[str, str | None]]:
    """Runs every scenario test in a pytest of its own, as a person would from the repository root,
    and returns the tests that started and each test's skip reason, None when it did not skip."""
    (tmp_path / "started_plugin.py").write_text(STARTED)
    log = tmp_path / "started.log"
    log.touch()
    report = tmp_path / "report.xml"
    base = {k: v for k, v in os.environ.items() if not k.startswith(("DSY_", "PYTEST_"))}
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            *select([]),
            "-p",
            "started_plugin",
            "-p",
            "no:cacheprovider",
            f"--basetemp={tmp_path / 'inner'}",
            f"--junitxml={report}",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**base, "PYTHONPATH": str(tmp_path), "STARTED_LOG": str(log), **env},
        timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    skipped = {
        case.get("name"): None if (skip := case.find("skipped")) is None else skip.get("message")
        for case in ET.parse(report).iter("testcase")
    }
    return log.read_text().split(), skipped


SCENARIO_TESTS = [test.split("::")[1] for test in select([])]


def test_without_the_lock_every_scenario_is_skipped_before_it_starts(tmp_path):
    started, skipped = run_scenarios(tmp_path, {})
    assert started == []
    assert skipped == dict.fromkeys(
        SCENARIO_TESTS, "needs the cluster lock, run `just checkpoint-e2e`"
    )


def test_under_the_lock_the_recipe_holds_every_scenario_starts(tmp_path):
    started, skipped = run_scenarios(tmp_path, {"DSY_CLUSTER_LOCK_HELD": "1"})
    assert started == SCENARIO_TESTS
    assert skipped == dict.fromkeys(SCENARIO_TESTS)
