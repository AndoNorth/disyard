"""The verdicts of N.3 against fakes (issue #1024: no job is lost, none is started twice and the
live-job accounting recovers after the restart, in each of the nine windows)."""

from collections import Counter

import pytest
from dsy_acceptance.failures.intake import crash
from dsy_acceptance.failures.intake.harness import Run, entry_for
from dsy_faults.runner import catalogue


class Marks:
    def disruption(self, *args):
        self.args = args


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_PRESET", "ci")
    monkeypatch.setenv("DSY_HOST", "host")
    monkeypatch.setenv("DSY_SHA", "a" * 40)
    return Run(entry_for("crash_window_rows"), tmp_path, Marks())


def scenario(run, *, ended="succeeded", workflows=1, live=3.0, cap=10.0, seen="rows written"):
    calls = []
    ids = ["j1", "j2"]
    verdict = crash.crash_window(
        run,
        crash.WINDOWS["crash_window_rows"],
        begin=lambda: ids,
        observed=lambda: seen,
        kill=lambda: calls.append("kill"),
        ready=lambda: True,
        recover=lambda: calls.append("resend"),
        restored=lambda: True,
        status=lambda job: ended,
        workflows=lambda jobs: Counter({j: workflows for j in jobs}),
        live=lambda: live,
        cap=lambda: cap,
        expect="succeeded",
        wait_s=1,
        bound_s=1,
        ended_s=1,
    )
    return verdict, calls


def test_the_nine_windows_are_the_catalogue_ids_of_the_scenario():
    in_catalogue = {e.id for e in catalogue() if e.scenario == "controller_crash_windows"}
    assert set(crash.WINDOWS) == in_catalogue
    assert len(in_catalogue) == 9


def test_a_window_is_passed_when_every_job_ended_once_under_the_cap(run):
    verdict, calls = scenario(run)
    assert verdict.outcome == "pass"
    assert verdict.invariants == {"no_job_lost": True, "no_job_doubled": True, "caps_hold": True}
    assert calls == ["kill", "resend"]


@pytest.mark.parametrize(
    ("changes", "broken"),
    [
        ({"ended": "failed"}, "no_job_lost"),
        ({"workflows": 2}, "no_job_doubled"),
        ({"live": 11.0}, "caps_hold"),
        ({"cap": 0.0}, "caps_hold"),
    ],
)
def test_a_broken_invariant_is_reported_by_name(run, changes, broken):
    verdict, _ = scenario(run, **changes)
    assert [name for name, held in verdict.invariants.items() if not held] == [broken]


def test_a_state_that_never_held_kills_nothing_and_is_not_reachable(run):
    verdict, calls = scenario(run, seen=None)
    assert verdict.outcome == "not_reachable"
    assert calls == []


def test_the_sampler_keeps_the_largest_reading_and_skips_one_that_fails():
    readings = iter([2.0, "boom", 5.0, 3.0])

    def read():
        value = next(readings, 1.0)
        if value == "boom":
            raise OSError("pod restarting")
        return value

    with crash.Sampler(read, every_s=0.01) as sampler:
        while sampler.peak < 5.0:
            pass
    assert sampler.peak == 5.0
