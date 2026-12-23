"""A plain pytest run over the package must not put work on the live cluster: without the cluster
lock that `just e2e` and `just failures` hold, no end to end scenario and no failure scenario of the
catalogue gets past its setup, and under it each does. The other tests of the failure folder run
either way. Runs without a cluster: the inner runs only plan their fixtures and call no test."""

import json
import os
import subprocess
import sys
from pathlib import Path

from dsy_faults.runner import catalogue

ROOT = Path(__file__).resolve().parents[3]
E2E = "packages/acceptance/tests/e2e"
FAILURES = "packages/acceptance/tests/failures"

# A plugin of the inner run that logs the tests it collected, the skip reason of each setup, and
# every fixture set up while a test was being set up.
RECORDER = """
import json
import os

import pytest

current = None


def log(**entry):
    with open(os.environ["RECORD_LOG"], "a") as out:
        out.write(json.dumps(entry) + "\\n")


@pytest.hookimpl(trylast=True)
def pytest_collection_finish(session):
    for item in session.items:
        log(collected=item.nodeid)


def pytest_runtest_logstart(nodeid, location):
    global current
    current = nodeid


@pytest.hookimpl(wrapper=True)
def pytest_fixture_setup(fixturedef, request):
    log(fixture=fixturedef.argname, test=current)
    return (yield)


def pytest_runtest_logreport(report):
    if report.when == "setup":
        reason = report.longrepr[2].removeprefix("Skipped: ") if report.skipped else None
        log(test=report.nodeid, skipped=reason)
"""


def run_plain(tmp_path: Path, env: dict) -> tuple[list[str], dict[str, str | None], list[str]]:
    """Runs both folders in a pytest of its own with no marker expression, as a person would from
    the repository root, and returns the tests it collected, each test's skip reason, None when it
    did not skip, and the tests that had a fixture set up."""
    (tmp_path / "recorder_plugin.py").write_text(RECORDER)
    log = tmp_path / "record.log"
    log.touch()
    base = {k: v for k, v in os.environ.items() if not k.startswith(("DSY_", "PYTEST_"))}
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            E2E,
            FAILURES,
            "--setup-plan",
            "-p",
            "recorder_plugin",
            "-p",
            "no:cacheprovider",
            f"--basetemp={tmp_path / 'inner'}",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**base, "PYTHONPATH": str(tmp_path), "RECORD_LOG": str(log), **env},
        timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    entries = [json.loads(line) for line in log.read_text().splitlines()]
    collected = [e["collected"] for e in entries if "collected" in e]
    skipped = {e["test"]: e["skipped"] for e in entries if "skipped" in e}
    set_up = [e["test"] for e in entries if "fixture" in e]
    return collected, skipped, set_up


def scenarios(collected: list[str]) -> dict[str, str]:
    """The skip reason each scenario gives without the lock: every test of the e2e folder, and the
    test of each catalogue entry, which names its id."""
    e2e = {
        test: "needs the cluster lock, run `just e2e`" for test in collected if test.startswith(E2E)
    }
    failures = {
        entry.test: f"needs the cluster lock, run `just failures -k {entry.id}`"
        for entry in catalogue()
    }
    return e2e | failures


def test_without_the_lock_no_scenario_gets_past_its_setup(tmp_path):
    collected, skipped, set_up = run_plain(tmp_path, {})
    refused = scenarios(collected)
    assert {test.split("::")[0] for test in refused if test.startswith(E2E)} == {
        str(path.relative_to(ROOT)) for path in (ROOT / E2E).glob("test_*.py")
    }
    assert skipped == {test: refused.get(test) for test in collected} | refused
    assert set(refused).isdisjoint(set_up)


def test_under_the_lock_every_scenario_gets_past_its_setup(tmp_path):
    collected, skipped, _ = run_plain(tmp_path, {"DSY_CLUSTER_LOCK_HELD": "1"})
    assert set(scenarios(collected)) <= set(collected)
    assert skipped == dict.fromkeys(collected)
