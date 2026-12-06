"""The verdicts of N.1 against fakes (issue #1022: no job lost or doubled, the reconciler
republishes an unconfirmed publish, one workflow per job, a redelivered start is a repeat)."""

import itertools
import json
from collections import Counter

import pytest
from dsy_acceptance.failures.intake import broker
from dsy_acceptance.failures.intake.harness import Run, dashboard_url, entry_for
from dsy_faults.record import read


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


class World:
    """Two batches of jobs: the one submitted into a broker outage holds no receipt until the
    broker is ready again."""

    def __init__(self, ended="succeeded", workflows=1):
        self.up, self.ended, self.per_job, self.next = False, ended, workflows, 0
        self.deleted = False

    def submit(self, count):
        ids = [f"job-{self.next + n}" for n in range(count)]
        self.next += count
        return ids

    def ready(self):
        self.up = True
        return True

    def published(self, ids):
        return {j: self.up or not self.deleted or int(j.split("-")[1]) < 4 for j in ids}

    def workflows(self, ids):
        return Counter({j: self.per_job for j in ids})


def restart(run, world, **over):
    def delete():
        world.deleted = True

    args = dict(
        submit=world.submit,
        in_flight=lambda ids: True,
        delete_broker=delete,
        broker_ready=world.ready,
        published=world.published,
        status=lambda j: world.ended,
        workflows=world.workflows,
        bound_s=5,
        ended_s=5,
    )
    return broker.broker_restart(run, **{**args, **over})


def test_a_publish_left_unconfirmed_is_republished_and_no_job_is_lost_or_doubled(make_run):
    run = make_run("broker_restart")
    verdict = restart(run, World())
    assert verdict.outcome == "pass"
    assert verdict.invariants == {"no_job_lost": True, "no_job_doubled": True}
    assert "the reconciler republished 4 rows" in run.observed


def test_a_job_that_ends_failed_is_a_lost_job(make_run):
    verdict = restart(make_run("broker_restart"), World(ended="failed"))
    assert verdict.invariants["no_job_lost"] is False


def test_two_workflows_for_one_job_is_a_doubled_job(make_run):
    verdict = restart(make_run("broker_restart"), World(workflows=2))
    assert verdict.invariants["no_job_doubled"] is False


def test_a_restart_that_leaves_every_publish_confirmed_did_not_reach_the_unconfirmed_path(make_run):
    world = World()
    world.published = lambda ids: {j: True for j in ids}
    verdict = restart(make_run("broker_restart"), world)
    assert verdict.outcome == "not_reachable"


def redelivery(run, *, repeats, workflows=1, attempts=2):
    calls = {"n": 0}
    killed = []
    frozen = []
    counter = itertools.count(1)

    def submit(count):
        calls["n"] += 1
        return [f"a{calls['n']}-{n}" for n in range(count)]

    verdict = broker.intake_redelivery(
        run,
        hold=killed.clear,
        submit=submit,
        release=lambda: None,
        started=lambda ids: next(counter),
        drop_acks=lambda: (frozen.append("DROP"), lambda: frozen.append("LIFT"))[1],
        delete_admission=lambda: killed.append(1),
        admission_ready=lambda: True,
        repeats=lambda: repeats,
        queue_held=lambda: 0 if killed else 1,
        status=lambda j: "succeeded",
        workflows=lambda ids: Counter({j: workflows for j in ids}),
        bound_s=5,
        ended_s=5,
        attempts=attempts,
        jobs=10,
    )
    return verdict, frozen, killed


def test_a_redelivered_start_settled_as_a_repeat_with_one_workflow_each_passes(make_run):
    verdict, frozen, killed = redelivery(make_run("intake_redelivery"), repeats=1)
    assert frozen == ["DROP", "LIFT"]
    assert verdict.outcome == "pass"
    assert verdict.invariants == {"no_job_lost": True, "no_job_doubled": True}


def test_a_kill_that_no_redelivery_followed_is_retried_and_then_not_reachable(make_run):
    run = make_run("intake_redelivery")
    verdict, frozen, _ = redelivery(run, repeats=0, attempts=2)
    assert verdict.outcome == "not_reachable"
    assert frozen == ["DROP", "LIFT"] * 2
    assert sum("met an existing workflow" in o for o in run.observed) == 2


def test_a_second_workflow_after_the_redelivery_fails_the_run(make_run):
    verdict, _, _ = redelivery(make_run("intake_redelivery"), repeats=1, workflows=2)
    assert verdict.outcome == "fail"


def test_the_record_of_a_finished_run_names_the_dashboard_of_its_window(make_run, tmp_path):
    run = make_run("broker_restart")
    run.started_s = 1000.0
    run.disrupt()
    path = run.finish("pass", {"no_job_lost": True, "no_job_doubled": True}, run.disrupted_s + 20)
    written = read(path)
    assert written.dashboard_url.startswith("http://127.0.0.1:13000/d/intake-admission")
    assert written.durations.recovery_s == pytest.approx(20)
    assert json.loads(path.read_text())["id"] == "broker_restart"


def test_the_dashboard_window_has_a_minute_of_margin():
    url = dashboard_url(100.0, 200.0)
    assert "from=40000" in url and "to=260000" in url
