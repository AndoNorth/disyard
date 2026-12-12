"""Pod slot tests, run by `just ci`: requests equal limits in every preset."""

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PRESETS = ["ci", "dev", "soak"]


def slots(preset, root=ROOT):
    return subprocess.run(
        [root / "scripts/cluster/slots.sh", preset], cwd=root, capture_output=True, text=True
    )


@pytest.mark.parametrize("preset", PRESETS)
def test_slots_have_requests_equal_to_limits(preset):
    run = slots(preset)
    assert run.returncode == 0, run.stdout + run.stderr
    for pool in ("compile", "simulate", "aggregate"):
        assert f"slot {pool}:" in run.stdout


def test_unequal_requests_are_refused(tree_copy):
    target = tree_copy / "deploy/presets/slots/ci.yaml"
    target.write_text(
        target.read_text().replace(
            "requests: {cpu: 750m, memory: 1Gi}", "requests: {cpu: 800m, memory: 512Mi}", 1
        )
    )
    run = slots("ci", tree_copy)
    assert run.returncode == 1
    assert "differs from limit" in run.stderr


def test_slot_that_fits_the_allocatable_but_not_after_daemons_is_refused(tree_copy):
    # 1,160 MiB fits the 1,184 MiB allocatable but not the 1,134 MiB left after daemons.
    target = tree_copy / "deploy/presets/slots/ci.yaml"
    target.write_text(target.read_text().replace("memory: 1Gi", "memory: 1160Mi"))
    run = slots("ci", tree_copy)
    assert run.returncode == 1
    assert "DOES NOT FIT" in run.stdout


def test_slot_one_millicore_above_what_the_daemons_leave_is_refused(tree_copy):
    # A 1 CPU ci node has 900m allocatable and 799m after kindnet's 100m and the
    # node-reader's 1m, so an 800m slot stays Pending on the cluster.
    target = tree_copy / "deploy/presets/slots/ci.yaml"
    target.write_text(target.read_text().replace("cpu: 750m", "cpu: 800m"))
    run = slots("ci", tree_copy)
    assert run.returncode == 1
    assert "slot compile: 800m" in run.stdout and "DOES NOT FIT" in run.stdout
