"""A record is written from a catalogue entry with its bound derived from the contracts.

Intent: issue #1013, R.1 acceptance: a recovery of 103 s against a bound of 115 s passes the check,
a recovery of 140 s is marked over while the verdict stays pass, and a broken invariant forces fail.
"""

import json
import subprocess
from pathlib import Path

import pytest
import yaml
from dsy_faults import record
from dsy_faults.record import RecordError
from dsy_faults.runner import catalogue

ROOT = Path(__file__).resolve().parents[3]
ENV = {
    "DSY_PRESET": "ci",
    "DSY_HOST": "desktop",
    "DSY_SHA": "1d5c2cc0f3a96e5c0f6f6a4c9e1c2f3b4d5e6f70",
}


@pytest.fixture
def entry():
    return next(e for e in catalogue() if e.id == "worker_crash_hard")


def expected_bound_s(entry) -> float:
    """The heartbeat timeout read from the contract file, plus the entry's two estimates."""
    pools = yaml.safe_load((ROOT / "contracts/temporal/pools.yaml").read_text())
    estimates = [i.value for i in entry.bound.inputs.values() if i.kind == "estimate"]
    return pools["pools"]["simulate"]["heartbeat_s"] + sum(estimates)


def build(entry, recovery_s, invariants=None, **extra):
    return record.build(
        entry,
        observed=["a replacement attempt started", "the job succeeded once"],
        outcome="pass",
        invariants=invariants or {i: True for i in entry.invariants},
        recovery_s=recovery_s,
        total_s=187,
        environ=ENV,
        **extra,
    )


def check_sh(path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(ROOT / "contracts/scenario/check.sh"), str(path), "--as", "record"],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )


def test_a_recovery_inside_its_bound_passes_the_check(entry, tmp_path):
    result = build(entry, 103)
    assert result.bound.value_s == expected_bound_s(entry) == 115
    assert (result.verdict, result.bound.over) == ("pass", False)
    written = record.write(result, tmp_path)
    assert written == tmp_path / "worker_crash_hard.json"
    assert json.loads(written.read_text())["sha"] == ENV["DSY_SHA"]
    checked = check_sh(written)
    assert (checked.returncode, checked.stderr) == (0, "")


def test_a_recovery_over_its_bound_is_flagged_and_still_passes(entry, tmp_path):
    result = build(entry, 140)
    assert (result.verdict, result.bound.over) == ("pass", True)
    assert check_sh(record.write(result, tmp_path)).returncode == 0


def test_a_broken_invariant_forces_fail_and_the_check_accepts_it(entry, tmp_path):
    held = {i: True for i in entry.invariants}
    result = build(entry, 103, {**held, "no_job_doubled": False})
    assert result.verdict == "fail"
    assert check_sh(record.write(result, tmp_path)).returncode == 0


def test_an_unreachable_injection_with_no_recovery_is_not_a_pass_or_a_fail(entry):
    result = record.build(
        entry,
        observed=["the measured peak stayed under the limit"],
        outcome="not_reachable",
        invariants={i: True for i in entry.invariants},
        recovery_s=None,
        total_s=30,
        environ=ENV,
    )
    assert (result.verdict, result.bound.over) == ("not_reachable", False)


def test_a_record_must_answer_each_invariant_its_entry_declares(entry):
    with pytest.raises(RecordError, match="no_job_lost"):
        build(entry, 103, {"no_job_doubled": True, "outputs_per_attempt": True})


@pytest.mark.parametrize("missing", ["DSY_PRESET", "DSY_HOST", "DSY_SHA"])
def test_a_record_names_what_it_ran_on_or_is_not_written(entry, missing):
    environ = {k: v for k, v in ENV.items() if k != missing}
    with pytest.raises(RecordError, match=missing):
        record.build(
            entry,
            observed=["x"],
            outcome="pass",
            invariants={i: True for i in entry.invariants},
            recovery_s=1,
            total_s=1,
            environ=environ,
        )
