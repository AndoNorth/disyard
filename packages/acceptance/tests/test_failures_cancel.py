"""The verdicts of N.4 against fakes (issue #1025: a cancel or terminate acts on the job row first,
an unstarted job is never started, a running task stops within 0.8 times the heartbeat timeout
and is flagged over past it without failing, a dependent does not start)."""

import contextlib
from collections import Counter
from types import SimpleNamespace

import pytest
from dsy_acceptance.failures.intake import cancel
from dsy_acceptance.failures.intake.harness import Run, entry_for
from dsy_faults.record import read

BOUND_S = 48.0


class Marks:
    def disruption(self, *args):
        self.args = args


@pytest.fixture
def make_run(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_PRESET", "ci")
    monkeypatch.setenv("DSY_HOST", "host")
    monkeypatch.setenv("DSY_SHA", "a" * 40)

    def make(scenario_id: str) -> Run:
        return Run(entry_for(scenario_id), tmp_path, Marks())

    return make


def row(type_, task=None):
    return SimpleNamespace(type=f"dev.dsy.{type_}.v1", task_id=task)


class World:
    """Jobs of a scenario: the first `jobs` run a task, the next `jobs` have not started. A
    request on a running job writes the request event and ends it once its worker stops the task,
    and a request on a job that never started ends it on the row."""

    def __init__(self, stop, run, jobs=1, took_s=5.0, **faults):
        self.stop, self.run, self.jobs, self.took_s, self.faults = stop, run, jobs, took_s, faults
        self.status_of, self.history, self.sent, self.held = {}, {}, [], False
        self.ids, self.ran = [], set()

    def submit(self, count):
        ids = [f"job-{len(self.ids) + n}" for n in range(count)]
        self.ids += ids
        for job in ids:
            self.status_of[job] = "running" if not self.held else "accepted"
            if not self.held:
                self.ran.add(job)
            self.history[job] = [row("job.accepted")]
        return ids

    def running(self, ids):
        return [j for j in ids if self.status_of[j] == "running"]

    @contextlib.contextmanager
    def hold(self):
        self.held = True
        try:
            yield
        finally:
            self.held = False
            for job in self.history:
                if self.faults.get("starts_after") and self.status_of[job] == self.stop.ended:
                    self.history[job].append(row("job.started"))

    def request(self, ids):
        self.sent = ids
        for job in ids:
            if (
                self.history[job][-1].type.endswith("job.accepted.v1")
                and self.status_of[job] == "accepted"
            ):
                self.status_of[job] = self.stop.ended
                self.history[job] += [
                    row(f"job.{self.stop.action}.requested"),
                    row(f"job.{self.stop.ended}"),
                ]
            else:
                if not self.faults.get("no_row"):
                    self.history[job].append(row(self.stop.asked))
                self.pending = True
        return [
            {"outcome": "applied" if self.status_of[j] == self.stop.ended else "requested"}
            for j in ids
        ]

    def status(self, job):
        if self.status_of[job] == "running" and getattr(self, "pending", False):
            if self.faults.get("never_ends"):
                return "running"
            self.status_of[job] = self.faults.get("final", self.stop.ended)
            self.history[job].append(row(f"job.{self.stop.ended}"))
            if self.faults.get("dependent"):
                self.history[job].append(row("task.placed", cancel.DEPENDENT))
        return self.status_of[job]

    def events(self, job):
        return self.history[job]

    def workflows(self, ids):
        if self.faults.get("doubled"):
            return Counter({j: 2 for j in ids})
        started = {j: any(r.type.endswith("job.started.v1") for r in self.history[j]) for j in ids}
        return Counter({j: int(started[j] or j in self.ran) for j in ids})

    def stopped(self, ids):
        return {j: self.run.disrupted_s + self.took_s for j in ids if self.sent}


def go(make_run, scenario_id="cancel_single", peak=1.0, **faults):
    run = make_run(scenario_id)
    stop = cancel.STOPS[scenario_id]
    jobs = 3 if stop.batch else 1
    world = World(stop, run, jobs, **faults)

    def hold():
        return world.hold()

    verdict = cancel.stop_jobs(
        run,
        stop,
        submit=world.submit,
        running=world.running,
        hold=hold,
        request=world.request,
        status=world.status,
        events=world.events,
        workflows=world.workflows,
        stopped=world.stopped,
        quiet=lambda: True,
        live=lambda: peak,
        cap=lambda: 10.0,
        jobs=jobs,
        wait_s=2,
        bound_s=BOUND_S,
        ended_s=2,
        patience_s=2,
    )
    return run, verdict, world


@pytest.mark.parametrize("scenario_id", list(cancel.STOPS))
def test_every_job_ends_in_the_status_of_the_action_and_the_promise_holds(make_run, scenario_id):
    run, verdict, world = go(make_run, scenario_id)
    assert verdict.outcome == "pass", run.observed
    assert verdict.invariants == {"no_job_lost": True, "no_job_doubled": True, "caps_hold": True}
    assert {world.status_of[j] for j in world.ids} == {cancel.STOPS[scenario_id].ended}


def test_a_task_that_stops_after_the_bound_is_flagged_over_and_does_not_fail(make_run, tmp_path):
    run, verdict, _ = go(make_run, took_s=BOUND_S + 10)
    assert verdict.outcome == "pass", run.observed
    written = read(run.finish(verdict.outcome, verdict.invariants, verdict.recovered_s))
    assert written.bound.over is True
    assert written.bound.value_s == BOUND_S
    assert written.durations.recovery_s == pytest.approx(BOUND_S + 10, abs=1.0)


def test_a_task_that_stops_inside_the_bound_is_not_over(make_run):
    run, verdict, _ = go(make_run, took_s=3.0)
    written = read(run.finish(verdict.outcome, verdict.invariants, verdict.recovered_s))
    assert written.bound.over is False
    assert written.durations.recovery_s == pytest.approx(3.0, abs=1.0)


def test_a_job_that_never_started_and_starts_after_admission_is_back_fails(make_run):
    _, verdict, _ = go(make_run, starts_after=True)
    assert verdict.outcome == "fail"


def test_a_dependent_task_that_starts_fails(make_run):
    _, verdict, _ = go(make_run, dependent=True)
    assert verdict.outcome == "fail"


def test_a_request_that_is_not_on_the_row_before_the_job_ends_fails(make_run):
    _, verdict, _ = go(make_run, no_row=True)
    assert verdict.outcome == "fail"


def test_a_running_job_that_ends_in_another_status_is_a_lost_job(make_run):
    _, verdict, _ = go(make_run, final="succeeded")
    assert verdict.invariants["no_job_lost"] is False
    assert verdict.outcome == "fail"


def test_two_workflows_for_one_job_is_a_doubled_job(make_run):
    _, verdict, _ = go(make_run, doubled=True)
    assert verdict.invariants["no_job_doubled"] is False


def test_live_jobs_past_the_cap_break_the_cap_invariant(make_run):
    _, verdict, _ = go(make_run, peak=11.0)
    assert verdict.invariants["caps_hold"] is False


def test_a_job_that_never_ends_fails_after_its_wait(make_run):
    _, verdict, _ = go(make_run, never_ends=True)
    assert verdict.outcome == "fail"
    assert verdict.recovered_s is None


def test_a_task_that_never_runs_is_not_reachable(make_run):
    run = make_run("cancel_single")
    verdict = cancel.stop_jobs(
        run,
        cancel.STOPS["cancel_single"],
        submit=lambda n: ["job-0"],
        running=lambda ids: [],
        hold=contextlib.nullcontext,
        request=lambda ids: [],
        status=lambda j: "running",
        events=lambda j: [],
        workflows=lambda ids: Counter(),
        stopped=lambda ids: {},
        quiet=lambda: True,
        live=lambda: 0.0,
        cap=lambda: 1.0,
        jobs=1,
        wait_s=0.1,
        bound_s=BOUND_S,
        ended_s=1,
        patience_s=1,
    )
    assert verdict.outcome == "not_reachable"
