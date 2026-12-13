"""Scheduled `controls`: the clock, the jobs a selector may reach, and resume."""

from datetime import UTC, datetime

import pytest
from dsy_loadgen.control import Controller, Executor, Job, Scheduler
from dsy_loadgen.ledger import LedgerWriter, RunDir, read
from dsy_loadgen.models import IDS_INLINE_MAX, ControlLine, NoteLine, Scenario
from dsy_loadgen.reconcile import Reads
from dsy_loadgen.runner import STOP_STEP_S, Stop


class FakeClock:
    def __init__(self, start=1_000.0):
        self.time, self.slept = start, []

    def now(self):
        return self.time

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.time += seconds


def by_index(api, run, call, tenant="acme"):
    """The statuses of the jobs of a call, in the order of their entry index."""
    key = f"s-{run}-{call}"
    return [api.job_by_key(tenant, f"{key}/{i}").status for i in range(3)]


@pytest.fixture
def schedule(api, submit, scenario):
    """The scheduler of a scenario over a ledger submitted to the fake, with an injected clock."""

    def build(run_id, controls, tenants=("acme",), per_call=3, **kwargs):
        doc = scenario(controls)
        directory = submit(run_id, tenants=tenants, per_call=per_call, doc=doc)
        lines, _ = read(directory.ledger)
        clock = FakeClock()
        writer = LedgerWriter.open(directory.ledger)
        executor = Executor(
            lines, writer, directory, Controller(api.control_url),
            Reads(api.dispatch_url, api.control_url),
            now=lambda: datetime.fromtimestamp(clock.now(), UTC), clock=clock,
        )  # fmt: skip
        scheduler = Scheduler(Scenario.model_validate(doc), executor, clock=clock, **kwargs)
        return scheduler, clock, directory, writer

    return build


def test_a_control_at_300_s_fires_at_300_s_of_the_run_clock(schedule):
    scheduler, clock, directory, writer = schedule(
        "t1", [{"at_s": 300, "action": "cancel", "selector": {}}]
    )
    start = clock.now() - 12.0
    scheduler.run(start)
    writer.close()
    [(at, fired)] = scheduler.fired
    assert at == 300
    assert abs(fired - 300) <= 1
    assert clock.slept == [pytest.approx(288.0)]
    [line] = [x for x in read(directory.ledger)[0] if x.kind == "control"]
    assert line.counts.applied == 3
    assert line.ts == datetime.fromtimestamp(start + 300, UTC)


def test_a_stop_ends_the_wait_for_a_control_without_firing_it(schedule):
    """A run stopped by SIGTERM waits for no control that is still to come."""
    scheduler, clock, _, writer = schedule(
        "t9", [{"at_s": 300, "action": "cancel", "selector": {}}]
    )
    stop = Stop()
    sleep = clock.sleep

    def stopped_after(seconds):
        sleep(seconds)
        stop.set()

    clock.sleep = stopped_after
    scheduler.run(clock.now(), stop)
    writer.close()
    assert scheduler.fired == []
    assert clock.slept == [STOP_STEP_S]


def test_controls_fire_in_the_order_of_their_offsets(schedule):
    scheduler, clock, _, writer = schedule(
        "t2",
        [
            {"at_s": 50, "action": "pause", "selector": {"start": 2}},
            {"at_s": 10, "action": "pause", "selector": {"stop": 1}},
        ],
    )
    scheduler.run(clock.now())
    writer.close()
    assert [at for at, _ in scheduler.fired] == [10, 50]


def test_a_scheduled_cancel_spares_faulty_calls_and_jobs_that_have_ended(api, schedule):
    scheduler, clock, directory, writer = schedule(
        "t3",
        [{"at_s": 5, "action": "cancel", "selector": {}}],
        tenants=("acme", "e2e"),
    )
    ended = api.job_by_key("acme", "s-t3-0/0")
    api.set_status("acme", ended.job_id, "succeeded")
    before = api.calls["control-job"]

    scheduler.run(clock.now())
    writer.close()

    assert api.calls["control-job"] - before == 2
    assert by_index(api, "t3", 0) == ["succeeded", "cancelled", "cancelled"]
    assert [j.status for j in api.jobs_of("e2e", "s-t3-1")] == ["accepted"] * 3
    assert api.calls["control-batch"] == 0
    [line] = [x for x in read(directory.ledger)[0] if x.kind == "control"]
    assert ended.job_id not in line.job_ids
    assert line.counts.applied == 2


def test_a_scheduled_action_reaches_only_running_or_accepted_jobs(api, schedule):
    scheduler, clock, _, writer = schedule("t4", [{"at_s": 1, "action": "cancel", "selector": {}}])
    api.set_status("acme", api.job_by_key("acme", "s-t4-0/0").job_id, "running")
    api.set_status("acme", api.job_by_key("acme", "s-t4-0/1").job_id, "admitted")
    scheduler.run(clock.now())
    writer.close()
    assert by_index(api, "t4", 0) == ["running", "admitted", "cancelled"]
    assert api.job_by_key("acme", "s-t4-0/0").requested_action == "cancel"


def test_the_selector_picks_job_numbers_across_calls(api, schedule):
    scheduler, clock, _, writer = schedule(
        "t5",
        [{"at_s": 1, "action": "pause", "selector": {"start": 1, "every": 4}}],
        tenants=("acme", "acme"),
    )
    scheduler.run(clock.now())
    writer.close()
    assert by_index(api, "t5", 0) == ["accepted", "paused", "accepted"]
    assert by_index(api, "t5", 1) == ["accepted", "accepted", "paused"]


def test_the_observation_after_a_pause_waits_for_the_jobs_to_read_as_paused(api, schedule):
    scheduler, clock, directory, writer = schedule(
        "t5",
        [{"at_s": 10, "action": "pause", "selector": {}}],
    )
    jobs = [api.job_by_key("acme", f"s-t5-0/{i}") for i in range(3)]
    for job in jobs:
        api.set_status("acme", job.job_id, "running")
    sleep = clock.sleep

    def settle_after_two_polls(seconds):
        sleep(seconds)
        if len(clock.slept) > 2 and clock.now() > start + 10:
            for job in jobs:
                api.set_status("acme", job.job_id, "paused")

    start = clock.now()
    clock.sleep = settle_after_two_polls
    scheduler.run(start)
    writer.close()

    lines = read(directory.ledger)[0]
    [control] = [x for x in lines if x.kind == "control"]
    [observation] = [x for x in lines if x.kind == "observation"]
    assert control.counts.requested == 3
    assert observation.value == {"paused": 3}
    assert observation.ts > control.ts


def test_the_observation_after_a_pause_that_never_settles_reads_what_the_batch_holds(api, schedule):
    scheduler, clock, directory, writer = schedule(
        "t5b", [{"at_s": 10, "action": "pause", "selector": {}}]
    )
    for i in range(3):
        api.set_status("acme", api.job_by_key("acme", f"s-t5b-0/{i}").job_id, "running")
    start = clock.now()

    scheduler.run(start)
    writer.close()

    [observation] = [x for x in read(directory.ledger)[0] if x.kind == "observation"]
    assert observation.value == {"running": 3}
    assert clock.now() >= start + 10 + 30


def test_a_scheduled_resume_resumes_what_the_scheduled_pause_paused(api, schedule):
    scheduler, clock, directory, writer = schedule(
        "t6",
        [
            {"at_s": 10, "action": "pause", "selector": {"stop": 2}},
            {"at_s": 20, "action": "resume"},
        ],
    )
    api.set_status("acme", api.job_by_key("acme", "s-t6-0/2").job_id, "paused")

    scheduler.run(clock.now())
    writer.close()

    assert by_index(api, "t6", 0) == ["accepted", "accepted", "paused"]
    pause, resume = [x for x in read(directory.ledger)[0] if x.kind == "control"]
    assert (pause.action, resume.action) == ("pause", "resume")
    assert set(resume.job_ids) == set(pause.job_ids)
    assert resume.counts.applied == 2


def test_a_resume_with_nothing_paused_writes_an_empty_line_and_goes_on(schedule):
    scheduler, clock, directory, writer = schedule("t7", [{"at_s": 1, "action": "resume"}])
    scheduler.run(clock.now())
    writer.close()
    [line] = [x for x in read(directory.ledger)[0] if x.kind == "control"]
    assert line.job_ids == []
    assert line.counts.requested == line.counts.applied == 0


def test_a_refused_scheduled_call_does_not_stop_the_schedule(api, schedule):
    scheduler, clock, directory, writer = schedule(
        "t8",
        [
            {"at_s": 1, "action": "pause", "selector": {"stop": 1}},
            {"at_s": 2, "action": "cancel", "selector": {"start": 1}},
            {"at_s": 3, "action": "resume"},
        ],
    )
    job = api.job_by_key("acme", "s-t8-0/0")
    api.script_status("acme", job.job_id, ["accepted", "succeeded"])
    scheduler.run(clock.now())
    writer.close()
    assert [x.action for x in read(directory.ledger)[0] if x.kind == "control"] == [
        "pause", "cancel", "resume",
    ]  # fmt: skip


def test_the_faulty_predicate_is_the_callers_to_set(api, schedule):
    scheduler, clock, _, writer = schedule(
        "t9",
        [{"at_s": 1, "action": "cancel", "selector": {}}],
        tenants=("acme", "e2e"),
        faulty=lambda tenant: tenant == "acme",
    )
    scheduler.run(clock.now())
    writer.close()
    assert [j.status for j in api.jobs_of("acme", "s-t9-0")] == ["accepted"] * 3
    assert [j.status for j in api.jobs_of("e2e", "s-t9-1")] == ["cancelled"] * 3


class _Stub:
    """A control that answers every job as applied, and a batch read of fixed counts."""

    def jobs(self, tenant, ids, action):
        from dsy_loadgen.control import Outcome

        out = Outcome()
        out.counts["applied"] = len(list(ids))
        return out

    def batch(self, tenant, key):
        return {"counts": {"cancelled": 1}}


def test_a_set_above_the_inline_limit_goes_to_an_ids_file(tmp_path):
    directory = RunDir("big", tmp_path).create()
    jobs = [
        Job(f"{i:08x}-0000-0000-0000-000000000000", "acme", "k", i)
        for i in range(IDS_INLINE_MAX + 1)
    ]
    with LedgerWriter.open(directory.ledger) as writer:
        note = NoteLine(kind="note", ts=datetime.now(UTC), run_id="big", text="x")
        executor = Executor([note], writer, directory, _Stub(), _Stub())
        executor.jobs(jobs, "cancel")
    [line] = [x for x in read(directory.ledger)[0] if x.kind == "control"]
    assert line.job_ids is None and line.ids_file == "controls/1.ids"
    assert (directory.path / line.ids_file).read_text().split() == [j.job_id for j in jobs]
    assert isinstance(line, ControlLine) and line.counts.applied == IDS_INLINE_MAX + 1


def test_a_resumed_run_leaves_out_the_controls_its_ledger_holds_and_still_resumes_the_paused(
    api, schedule
):
    first, clock, _, writer = schedule(
        "t7", [{"at_s": 10, "action": "pause", "selector": {"stop": 2}}]
    )
    first.run(clock.now())
    assert by_index(api, "t7", 0) == ["paused", "paused", "accepted"]
    both = [
        {"at_s": 10, "action": "pause", "selector": {"stop": 2}},
        {"at_s": 20, "action": "resume"},
    ]
    again = Scheduler(
        Scenario.model_validate(first.scenario.model_dump(mode="json") | {"controls": both}),
        first.executor,
        clock=clock,
    )
    before = api.calls["control-job"]
    again.run(clock.now())
    writer.close()
    assert [at for at, _ in again.fired] == [20]
    assert api.calls["control-job"] - before == 2
    assert by_index(api, "t7", 0) == ["accepted"] * 3
