"""The verdicts of N.1 against fakes (issue #1022: no job lost or doubled, the reconciler
republishes an unconfirmed publish, one workflow per job, a redelivered start is a repeat)."""

import ast
import itertools
import json
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
from dsy_acceptance.e2e.intake import Letter
from dsy_acceptance.failures.intake import broker, poison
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


# N.2 (issue #1023): the intake poison cases, the replay of a terminal job, the poison task and the
# wrapped N4 test.


def letter_line(reason, queue="intake.e2e.standard"):
    return f"1 {reason} detail - - - {queue} 2026-12-07T10:00:00Z"


class Dlq:
    """The dead-letter tool of a broker: `letters` are what it holds as (reason, body), and a
    published poison body lands as a letter of `lands` when the broker takes it."""

    def __init__(self, letters=(), lands=None, keeps_body=True):
        self.letters = list(letters)
        self.lands, self.keeps_body = lands, keeps_body
        self.purged = False

    def publish(self, body):
        if self.lands:
            self.letters.append((self.lands, body if self.keeps_body else b"changed"))
        return True

    def __call__(self, command, *args):
        if command == "list":
            return "\n".join(letter_line(r) for r, _ in self.letters) + "\ncount\n"
        if command == "show":
            return "\n".join(f"reason: {r}\nbody: {b.decode()}" for r, b in self.letters)
        assert command == "purge"
        self.purged = True
        self.letters.clear()
        return ""


def poison_run(make_run, scenario, case, dlq, *, alert=True, status="succeeded", workflows=1):
    run = make_run(scenario)
    verdict = poison.poison_intake(
        run,
        case,
        body=b'{"specversion":"1.0","broken":true}',
        dlq=dlq,
        publish=dlq.publish,
        submit=lambda n: [f"job-{i}" for i in range(n)],
        status=lambda j: status,
        workflows=lambda ids: Counter({j: workflows for j in ids}),
        alert=lambda reason: alert,
        bound_s=0.2,
        ended_s=1,
    )
    return run, verdict


UNSUPPORTED = poison.Case(poison.PREVIOUS_MAJOR, "UNSUPPORTED_VERSION")


def test_an_event_that_dead_letters_with_its_reason_and_body_beside_a_job_that_ends_passes(
    make_run,
):
    dlq = Dlq(lands="UNSUPPORTED_VERSION")
    run, verdict = poison_run(make_run, "poison_previous_major", UNSUPPORTED, dlq)
    assert (verdict.outcome, verdict.invariants) == (
        "pass",
        {"no_job_lost": True, "no_job_doubled": True},
    )
    assert dlq.purged and dlq.letters == []
    assert any("holds the body" in o for o in run.observed)
    assert any("fired" in o for o in run.observed)


def test_a_dead_letter_with_another_reason_than_the_case_fails(make_run):
    dlq = Dlq(lands="MALFORMED")
    _, verdict = poison_run(make_run, "poison_previous_major", UNSUPPORTED, dlq)
    assert verdict.outcome == "fail"


def test_a_dead_letter_that_lost_the_original_body_fails(make_run):
    dlq = Dlq(lands="UNSUPPORTED_VERSION", keeps_body=False)
    run, verdict = poison_run(make_run, "poison_previous_major", UNSUPPORTED, dlq)
    assert verdict.outcome == "fail"
    assert any("does not hold the body" in o for o in run.observed)


def test_an_event_that_never_dead_letters_fails_after_its_wait(make_run):
    _, verdict = poison_run(make_run, "poison_previous_major", UNSUPPORTED, Dlq())
    assert verdict.outcome == "fail"


def test_an_alert_that_does_not_fire_is_recorded_and_does_not_fail_the_run(make_run, monkeypatch):
    monkeypatch.setattr(poison, "_fired", lambda alert, reason, bound: False)
    run, verdict = poison_run(
        make_run, "poison_previous_major", UNSUPPORTED, Dlq(lands="UNSUPPORTED_VERSION")
    )
    assert verdict.outcome == "pass"
    assert any("did not fire" in o for o in run.observed)


def test_a_job_beside_the_poison_that_does_not_end_succeeded_is_a_lost_job(make_run):
    _, verdict = poison_run(
        make_run,
        "poison_previous_major",
        UNSUPPORTED,
        Dlq(lands="UNSUPPORTED_VERSION"),
        status="failed",
    )
    assert verdict.outcome == "fail"
    assert verdict.invariants["no_job_lost"] is False


def test_letters_left_by_another_run_are_not_purged_and_the_case_is_not_reachable(make_run):
    dlq = Dlq(letters=[("MALFORMED", b"x")], lands="UNSUPPORTED_VERSION")
    _, verdict = poison_run(make_run, "poison_previous_major", UNSUPPORTED, dlq)
    assert verdict.outcome == "not_reachable"
    assert not dlq.purged and len(dlq.letters) == 1


class Replay:
    """A finished job whose replayed event admission settles as a skip of an ended job."""

    def __init__(self, settles=True, changes=False, dead_letters=False):
        self.skips, self.settles, self.changes = 0, settles, changes
        self.replayed, self.dlq = False, Dlq(lands="MALFORMED" if dead_letters else None)

    def replay(self, job_id):
        self.replayed = True
        self.skips += self.settles
        self.dlq.publish(b"x")
        return True

    def status(self, job_id):
        return "failed" if self.replayed and self.changes else "succeeded"


def replay(make_run, world):
    return poison.replay_terminal(
        make_run("poison_replay_terminal"),
        submit=lambda n: ["job-0"],
        status=world.status,
        workflows=lambda ids: Counter({j: 1 for j in ids}),
        events=lambda j: 9,
        replay=world.replay,
        repeats=lambda: world.skips,
        queue_held=lambda: 0,
        dlq=world.dlq,
        bound_s=0.2,
        ended_s=1,
    )


def test_a_replay_that_admission_settles_as_a_repeat_changes_nothing_and_passes(make_run):
    assert replay(make_run, Replay()).outcome == "pass"


def test_a_replay_that_no_admission_counter_saw_is_not_a_noop_it_is_unproven_and_fails(make_run):
    assert replay(make_run, Replay(settles=False)).outcome == "fail"


def test_a_replay_that_moves_the_job_out_of_its_status_fails(make_run):
    assert replay(make_run, Replay(changes=True)).outcome == "fail"


def test_a_replay_that_dead_letters_fails(make_run):
    assert replay(make_run, Replay(dead_letters=True)).outcome == "fail"


def event(type_, task, attempt, reason=None):
    body = {"data": {"reason": reason} if reason else {}}
    return SimpleNamespace(
        type=f"dev.dsy.{type_}.v1", task_id=task, attempt=attempt, body=json.dumps(body)
    )


def failing_job(attempts=2, reason="guest_failed: the fault workload traps", ended="failed"):
    rows = [event("task.attempt.failed", "sim", n, "guest_failed: trap") for n in range(attempts)]
    rows += [event("task.failed", "sim", attempts, reason), event("job.failed", None, 0, reason)]
    return {"status": ended}, rows


def poisoned(make_run, job, letters=0):
    """`letters` dead letters appear once the job is submitted."""
    status, rows = job
    calls = []
    return poison.poison_task(
        make_run("poison_task"),
        submit=lambda: "job-0",
        status=lambda j: status,
        events=lambda j: rows,
        workflows=lambda ids: Counter({j: 1 for j in ids}),
        letters=lambda: (
            calls.append(1)
            or [Letter("MALFORMED", "intake.e2e.standard")] * (letters * len(calls) // 2)
        ),
        attempts=2,
        bound_s=0.2,
    )


def test_a_task_that_used_its_attempts_ends_the_job_failed_with_a_typed_reason_and_no_letters(
    make_run,
):
    verdict = poisoned(make_run, failing_job())
    assert (verdict.outcome, verdict.invariants) == (
        "pass",
        {"no_job_lost": True, "no_job_doubled": True},
    )


def test_a_failing_task_that_leaves_a_dead_letter_fails(make_run):
    assert poisoned(make_run, failing_job(), letters=1).outcome == "fail"


def test_a_task_that_failed_fewer_times_than_its_attempts_fails(make_run):
    assert poisoned(make_run, failing_job(attempts=1)).outcome == "fail"


def test_a_job_reason_without_a_class_is_not_typed_and_fails(make_run):
    assert poisoned(make_run, failing_job(reason="it broke")).outcome == "fail"


def test_a_job_that_succeeds_beside_a_task_that_always_fails_fails(make_run):
    assert poisoned(make_run, failing_job(ended="succeeded")).outcome == "fail"


class Doubled:
    def __init__(self, count):
        self.count = count

    def accepted(self, since):
        return ["j1", "j2"]

    def workflows(self, ids):
        return Counter({"j1": 1, "j2": self.count})


def n4_node(tmp_path, body):
    file = tmp_path / "test_n4.py"
    file.write_text(body)
    return f"{file}::test_n4"


def test_the_wrapped_test_runs_as_it_is_and_its_pass_with_one_workflow_per_job_passes(
    make_run, tmp_path
):
    world = Doubled(1)
    verdict = poison.wrapped_n4(
        make_run("poison_message"),
        accepted_since=world.accepted,
        workflows=world.workflows,
        letters=list,
        node=n4_node(tmp_path, "def test_n4():\n    assert True\n"),
    )
    assert verdict.outcome == "pass"


def test_the_wrapped_test_that_fails_is_a_lost_job_and_a_second_workflow_is_a_doubled_one(
    make_run, tmp_path
):
    world = Doubled(2)
    verdict = poison.wrapped_n4(
        make_run("poison_message"),
        accepted_since=world.accepted,
        workflows=world.workflows,
        letters=list,
        node=n4_node(tmp_path, "def test_n4():\n    assert False\n"),
    )
    assert (verdict.outcome, verdict.invariants) == (
        "fail",
        {"no_job_lost": False, "no_job_doubled": False},
    )


SLOW_N4 = "import time\n\ndef test_n4():\n    time.sleep(3)\n"
BOTH = [Letter("MALFORMED", "q"), Letter("UNSUPPORTED_VERSION", "q")]


def test_recovery_is_when_both_dead_letters_land_not_when_the_wrapped_test_ends(make_run, tmp_path):
    world = Doubled(1)
    seen = iter([[], BOTH[:1]])
    began = time.time()
    verdict = poison.wrapped_n4(
        make_run("poison_message"),
        accepted_since=world.accepted,
        workflows=world.workflows,
        letters=lambda: next(seen, BOTH),
        node=n4_node(tmp_path, SLOW_N4),
        every_s=0.1,
    )
    assert verdict.outcome == "pass"
    assert verdict.recovered_s < began + 2.5


def test_recovery_is_the_end_of_the_wrapped_test_when_both_letters_never_show(make_run, tmp_path):
    world = Doubled(1)
    began = time.time()
    verdict = poison.wrapped_n4(
        make_run("poison_message"),
        accepted_since=world.accepted,
        workflows=world.workflows,
        letters=lambda: BOTH[:1],
        node=n4_node(tmp_path, SLOW_N4),
        every_s=0.1,
    )
    assert verdict.recovered_s >= began + 3


def test_the_wrapped_node_is_the_n4_test_of_the_end_to_end_suite():
    file, name = poison.N4.split("::")
    tree = ast.parse((Path(__file__).parent.parent.parent.parent / file).read_text())
    assert name in {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
