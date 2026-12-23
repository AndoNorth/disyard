"""Every test of the failure folder runs somewhere: a scenario of the catalogue when `just failures`
names it, a test that starts containers of its own in the integration tier, and every other test,
which needs no cluster, in the unit tier that CI runs. Runs without a cluster: the inner runs only
collect."""

import subprocess
import sys
from pathlib import Path

import pytest
from dsy_faults.runner import catalogue

ROOT = Path(__file__).resolve().parents[3]
FAILURES = "packages/acceptance/tests/failures"


def tier(name: str) -> str:
    """The marker expression of a tier, as the test scripts pass it."""
    return subprocess.run(
        ["bash", "-c", f'source scripts/lib/tiers.sh && printf %s "${{TIER_EXPR[{name}]}}"'],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def collected(*args: str) -> set[str]:
    """The tests an inner pytest collects from the failure folder, by file and function name."""
    done = subprocess.run(
        [sys.executable, "-m", "pytest", FAILURES, "--collect-only", "-q", "-p", "no:cacheprovider"]
        + list(args),
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return {line.split("[")[0] for line in done.stdout.splitlines() if "::" in line}


@pytest.fixture(scope="module")
def unit() -> set[str]:
    return collected("-m", tier("unit"))


def test_every_test_of_the_failure_folder_runs_in_a_tier_or_by_its_scenario_id(unit):
    scenarios = {entry.test for entry in catalogue()}
    integration = collected("-m", tier("integration"))
    assert collected() - unit - integration - scenarios == set()


def test_no_scenario_of_the_catalogue_runs_in_the_unit_tier(unit):
    assert {entry.test for entry in catalogue()} & unit == set()
