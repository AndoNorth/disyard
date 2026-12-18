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


def scenario(
    run,
    *,
    ended="succeeded",
    workflows=1,
    live=3.0,
    cap=10.0,
    seen="rows written",
    calls=None,
    **more,
):
    calls = [] if calls is None else calls
    ids = ["j1", "j2"]
    status = ended if callable(ended) else lambda job: ended
    found = workflows if callable(workflows) else lambda jobs: Counter({j: workflows for j in jobs})
    verdict = crash.crash_window(
        run,
        crash.WINDOWS["crash_window_rows"],
        begin=lambda: ids,
        observed=lambda: seen,
        kill=lambda: calls.append("kill"),
        ready=lambda: True,
        recover=lambda: calls.append("resend"),
        restored=lambda: True,
        status=status,
        workflows=found,
        live=lambda: live,
        cap=lambda: cap,
        **{"expect": ("succeeded",), "wait_s": 1, "bound_s": 1, "ended_s": 1, **more},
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


# A call of the dispatch windows holds more jobs than the ci pool runs in the scenario's time, so
# the scenario cancels them once each has its workflow and must still end inside its window.


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(crash, "READ_EVERY_S", 0.0)


def test_the_cancel_waits_for_every_job_to_have_its_workflow(run, quick):
    calls = []
    reads = iter([Counter({"j1": 1}), Counter({"j1": 1})])

    def workflows(jobs):
        found = next(reads, Counter({"j1": 1, "j2": 1}))
        calls.append(f"workflows {sorted(found)}")
        return found

    verdict, _ = scenario(
        run,
        ended=lambda job: {"j1": "succeeded", "j2": "cancelled"}[job],
        workflows=workflows,
        calls=calls,
        expect=("succeeded", "cancelled"),
        stop=lambda: calls.append("cancel"),
    )
    assert calls == [
        "kill",
        "resend",
        "workflows ['j1']",
        "workflows ['j1']",
        "workflows ['j1', 'j2']",
        "cancel",
        "workflows ['j1', 'j2']",
    ]
    assert verdict.outcome == "pass"
    assert "2 jobs ended: 1 cancelled, 1 succeeded" in run.observed


def test_a_job_with_no_workflow_is_never_cancelled_and_fails_the_window(run, quick):
    calls = []
    verdict, _ = scenario(
        run,
        workflows=lambda jobs: Counter({"j1": 1}),
        calls=calls,
        expect=("succeeded", "cancelled"),
        stop=lambda: calls.append("cancel"),
        ended_s=0,
    )
    assert "cancel" not in calls
    assert verdict.outcome == "fail"
    assert verdict.invariants["no_job_lost"] is False


def test_a_job_that_never_ends_is_a_failed_verdict_not_an_error(run):
    verdict, _ = scenario(run, ended="running", ended_s=0)
    assert verdict.outcome == "fail"
    assert verdict.invariants["no_job_lost"] is False
    assert run.observed[-1].startswith("no end of job j1 within")


def test_the_workflows_are_counted_once_the_intake_queue_is_drained(run, quick):
    """A message published again after the crash is still queued when the jobs end, and admission
    starting a second workflow from it is only seen after the queue drains."""
    reads = iter([False, False, True])
    drained = []

    def drain():
        drained.append(next(reads))
        return drained[-1]

    def workflows(jobs):
        return Counter({"j1": 1, "j2": 2 if drained[-1:] == [True] else 1})

    verdict, _ = scenario(run, workflows=workflows, drained=drain)
    assert drained == [False, False, True]
    assert verdict.invariants["no_job_doubled"] is False


def test_a_queue_that_never_drains_leaves_the_doubling_unproven(run, quick):
    verdict, _ = scenario(run, drained=lambda: False, ended_s=0)
    assert verdict.outcome == "pass"
    assert verdict.invariants == {"no_job_lost": True, "no_job_doubled": False, "caps_hold": True}
    assert run.observed[-2].startswith("no intake queue drained within")
