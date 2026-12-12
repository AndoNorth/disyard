"""`reconcile` classifies the entries of a ledger against the fake API."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from dsy_loadgen.cli import main
from dsy_loadgen.ledger import RunDir, read
from dsy_loadgen.models import EntryLine, ObservationLine
from dsy_loadgen.reconcile import Reads, Reconciler

from .conftest import SCENARIO, TS, request_line, run_line, write


def reconcile(*argv, api):
    return main(["reconcile", *argv, "--control-endpoint", api.control_endpoint])


def counts(run_id) -> dict:
    return json.loads((RunDir(run_id).path / "reconcile.json").read_text())["counts"]


def test_a_missing_job_is_lost_and_exits_1(api, submit, capsys):
    submit("l1", per_call=1)
    api.forget("acme", api.jobs_of("acme", "s-l1-0")[0].job_id)
    assert reconcile("l1", "--grace", "0", api=api) == 1
    assert "lost: 1" in capsys.readouterr().out
    assert counts("l1")["lost"] == 1


def test_a_missing_job_is_in_progress_until_its_grace_runs_out(api, submit):
    submit("l2", per_call=1)
    api.forget("acme", api.jobs_of("acme", "s-l2-0")[0].job_id)
    assert reconcile("l2", api=api) == 0
    assert counts("l2")["in_progress"] == 1


def test_a_job_that_a_foreign_writer_added_is_duplicated(api, submit, capsys):
    submit("d1", per_call=1)
    api.inject("acme", "s-d1-0", "someone-else")
    assert reconcile("d1", api=api) == 1
    assert "duplicated: 1" in capsys.readouterr().out


def test_a_job_still_running_after_the_grace_is_stuck(api, submit, capsys):
    submit("s1", per_call=1)
    api.set_status("acme", api.jobs_of("acme", "s-s1-0")[0].job_id, "running")
    assert reconcile("s1", "--grace", "0", api=api) == 1
    out = capsys.readouterr().out
    assert "stuck: 1" in out
    assert counts("s1")["stuck"] == 1


def test_a_job_inside_the_grace_is_in_progress_and_exits_0_once_all_end(api, submit):
    directory = submit("p1", per_call=2)
    for job in api.jobs_of("acme", "s-p1-0"):
        api.set_status("acme", job.job_id, "succeeded")
    assert reconcile("p1", api=api) == 0
    assert counts("p1")["completed"] == 2
    assert directory.ledger.is_file()


def test_an_answered_job_id_that_differs_from_the_computed_one_is_duplicated(api, submit):
    directory = submit("d2", per_call=1)
    lines, _ = read(directory.ledger)
    entry = next(x for x in lines if x.kind == "entry")
    other = "00000000-0000-4000-8000-000000000000"
    write(directory, [x.model_copy(update={"job_id": other}) if x is entry else x for x in lines])
    assert reconcile("d2", api=api) == 1
    report = json.loads((directory.path / "reconcile.json").read_text())
    assert report["counts"]["duplicated"] == 1
    detail = report["non_clean"][0]["detail"]
    assert other in detail
    assert entry.job_id in detail
    assert report["non_clean"][0]["class"] == "duplicated"


def test_a_ledger_cut_after_a_request_is_unknown_and_recover_reads_the_job_pages(api, submit):
    directory = submit("u1", per_call=3, cut=True)
    jobs = api.jobs_of("acme", "s-u1-0")
    api.set_status("acme", jobs[0].job_id, "succeeded")
    assert reconcile("u1", api=api) == 1
    assert counts("u1")["unknown"] == 3
    assert reconcile("u1", "--recover", api=api) == 0
    assert counts("u1")["unknown"] == 0
    assert (counts("u1")["completed"], counts("u1")["in_progress"]) == (1, 2)
    lines, _ = read(directory.ledger)
    assert sum(x.kind == "entry" for x in lines) == 3
    assert reconcile("u1", api=api) == 0


def test_recover_leaves_an_index_the_api_never_saw_unknown(api, submit):
    submit("u2", per_call=2, cut=True)
    api.forget("acme", api.jobs_of("acme", "s-u2-0")[0].job_id)
    assert reconcile("u2", "--recover", api=api) == 1
    assert counts("u2")["unknown"] == 1


@pytest.mark.parametrize(
    ("reject", "klass"), [([], "unexpected"), (["INVALID_PARAMS"], "rejected_expected")]
)
def test_a_rejected_entry_is_unexpected_unless_the_scenario_expects_its_reason(api, reject, klass):
    directory = RunDir("r1").create()
    scenario = {**SCENARIO, "expect": {"reject": reject}}
    rejected = EntryLine(
        kind="entry", ts=TS, run_id="r1", call_id="c0", batch_key="s-r1-0", index=0,
        key="s-r1-0/0", outcome="rejected", reason="INVALID_PARAMS",
    )  # fmt: skip
    write(
        directory,
        [
            run_line("r1", api.dispatch_endpoint, scenario, directory),
            request_line("r1", 0, 1, "s-r1-0"),
            rejected,
        ],
    )
    assert reconcile("r1", api=api) == (0 if reject else 1)
    assert counts("r1")[klass] == 1


def test_a_cancelled_job_is_stopped_expected_only_with_a_control_line(api, submit):
    directory = submit("c1", per_call=2)
    first, second = api.jobs_of("acme", "s-c1-0")
    for job in (first, second):
        api.set_status("acme", job.job_id, "cancelled")
    lines, _ = read(directory.ledger)
    from dsy_loadgen.models import ControlCounts, ControlLine

    control = ControlLine(
        kind="control", ts=TS, run_id="c1", action="cancel", job_ids=[first.job_id],
        counts=ControlCounts(applied=1, requested=1, noop=0, refused=0),
    )  # fmt: skip
    write(directory, [*lines, control])
    assert reconcile("c1", api=api) == 1
    assert (counts("c1")["stopped_expected"], counts("c1")["unexpected"]) == (1, 1)


def test_a_dead_lettered_job_is_unexpected_and_never_stuck(api, submit):
    from dsy_dispatchapi.models import DeadLetter

    submit("x1", per_call=1)
    job = api.jobs_of("acme", "s-x1-0")[0]
    letter = DeadLetter(dlq_reason="POISON", detail="bad", time=TS)
    api.set_status("acme", job.job_id, "accepted", dead_letter=letter)
    assert reconcile("x1", "--grace", "0", api=api) == 1
    assert (counts("x1")["unexpected"], counts("x1")["stuck"]) == (1, 0)


class Clock:
    def __init__(self, now: float, on_sleep=None):
        self.t, self.on_sleep = now, on_sleep

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds
        if self.on_sleep:
            self.on_sleep(self.t)


def seeded(api, submit, run_id, age_s):
    """A run whose one job was last seen at `running` `age_s` before the clock."""
    directory = submit(run_id, per_call=1)
    job = api.jobs_of("acme", f"s-{run_id}-0")[0]
    api.set_status("acme", job.job_id, "running")
    lines, _ = read(directory.ledger)
    clock = Clock(TS.timestamp() + 10 * 86_400)
    seen = ObservationLine(
        kind="observation", ts=TS + timedelta(seconds=10 * 86_400 - age_s), run_id=run_id,
        name="job", job_id=job.job_id, status="running",
    )  # fmt: skip
    reads = Reads(f"http://{api.dispatch_endpoint}", f"http://{api.control_endpoint}")
    return Reconciler([*lines, seen], reads, clock=clock), clock, job


@pytest.mark.parametrize(
    ("age_s", "klass"), [(14_399, "in_progress"), (14_400, "stuck"), (14_401, "stuck")]
)
def test_the_default_grace_is_counted_from_the_last_status_change(api, submit, age_s, klass):
    reconciler, _, _ = seeded(api, submit, f"g{age_s}", age_s)
    result = reconciler.run()
    assert result.counts[klass] == 1
    assert sum(result.counts.values()) == 1


def test_wait_follows_a_job_that_changes_status_inside_every_grace_period(api, submit):
    reconciler, clock, job = seeded(api, submit, "w1", 0)
    steps = {7_000: "admitted", 14_000: "running", 21_000: "resume-pending", 28_800: "succeeded"}
    start = clock.t
    reconciler.clock = Clock(
        start,
        lambda t: [
            api.set_status("acme", job.job_id, s) for at, s in steps.items() if t - start == at
        ],
    )
    result = reconciler.run(wait=True, poll_s=200)
    assert reconciler.clock.t - start == 28_800
    assert result.counts["completed"] == 1
    assert not result.failing()


def test_wait_ends_when_the_job_turns_stuck(api, submit):
    reconciler, clock, _ = seeded(api, submit, "w2", 0)
    result = reconciler.run(wait=True, poll_s=3_600)
    assert result.counts["stuck"] == 1
    assert clock.t >= TS.timestamp() + 10 * 86_400 + 14_400


def test_a_batch_that_the_api_lost_whole_is_lost_after_the_grace(api, submit):
    submit("l9", per_call=2)
    for job in api.jobs_of("acme", "s-l9-0"):
        api.forget("acme", job.job_id)
    assert reconcile("l9", "--grace", "0", api=api) == 1
    assert counts("l9")["lost"] == 2


def test_an_unready_api_is_refused_with_4(api, submit, capsys):
    submit("n1")
    api.ready = False
    assert reconcile("n1", api=api) == 4
    assert "refused" in capsys.readouterr().err


def test_a_missing_run_is_a_usage_error(api, capsys):
    assert reconcile("nosuch", api=api) == 2
    assert "no ledger" in capsys.readouterr().err


def test_the_table_lists_every_class(api, submit, capsys):
    submit("t1", per_call=1)
    reconcile("t1", api=api)
    out = capsys.readouterr().out
    for name in ("completed", "failed_expected", "unknown", "duplicated", "oldest stuck"):
        assert name in out


def test_reconcile_json_validates_against_the_contract_schema(api, submit):
    from dsy_loadgen.models import Reconcile

    submit("v1")
    reconcile("v1", api=api)
    Reconcile.model_validate_json((RunDir("v1").path / "reconcile.json").read_text())


@pytest.mark.parametrize(("age_s", "klass"), [(14_399, "in_progress"), (14_400, "lost")])
def test_a_missing_job_is_lost_once_the_grace_since_its_first_sighting_has_run_out(
    api, submit, age_s, klass
):
    reconciler, _, job = seeded(api, submit, f"m{age_s}", 0)
    api.forget("acme", job.job_id)
    sighting = reconciler._seen[job.job_id].model_copy(
        update={
            "status": "JOB_NOT_FOUND",
            "ts": reconciler._seen[job.job_id].ts - timedelta(seconds=age_s),
        }
    )
    reconciler._seen[job.job_id] = sighting
    assert reconciler.run().counts[klass] == 1


def test_two_job_ids_for_one_key_are_duplicated(api, submit):
    directory = submit("d3", per_call=1)
    lines, _ = read(directory.ledger)
    entry = next(x for x in lines if x.kind == "entry")
    again = entry.model_copy(
        update={"outcome": "duplicate", "job_id": "0" * 8 + "-0000-4000-8000-" + "0" * 12}
    )
    write(directory, [*lines, again])
    assert reconcile("d3", api=api) == 1
    assert counts("d3")["duplicated"] == 1


def test_a_resent_entry_with_the_same_job_id_counts_once(api, submit):
    directory = submit("d4", per_call=1)
    lines, _ = read(directory.ledger)
    entry = next(x for x in lines if x.kind == "entry")
    write(directory, [*lines, entry.model_copy(update={"outcome": "duplicate"})])
    assert reconcile("d4", api=api) == 0
    assert counts("d4")["in_progress"] == 1


@pytest.mark.parametrize(
    "resume_counts, klass",
    [(dict(applied=1, requested=1, noop=0, refused=0), "unexpected"),
     (dict(applied=0, requested=0, noop=0, refused=1), "paused_expected")],
)  # fmt: skip
def test_a_paused_job_is_expected_unless_a_resume_took_effect(api, submit, resume_counts, klass):
    from dsy_loadgen.models import ControlCounts, ControlLine

    directory = submit("pz", per_call=1)
    job = api.jobs_of("acme", "s-pz-0")[0]
    api.set_status("acme", job.job_id, "paused")
    lines, _ = read(directory.ledger)
    pause, resume = (
        ControlLine(
            kind="control", ts=TS, run_id="pz", action=action, job_ids=[job.job_id],
            counts=ControlCounts(**counts),
        )
        for action, counts in (
            ("pause", dict(applied=1, requested=1, noop=0, refused=0)),
            ("resume", resume_counts),
        )
    )  # fmt: skip
    write(directory, [*lines, pause, resume])
    reconcile("pz", api=api)
    assert counts("pz")[klass] == 1


# The times of an idle level 0 job as the live API answered them.
CREATED = datetime(2026, 12, 12, 15, 5, 47, 595724, tzinfo=UTC)
ENDED = datetime(2026, 12, 12, 15, 5, 52, 318184, tzinfo=UTC)


def test_times_keeps_each_ended_job_s_own_times_on_its_job_line_and_reads_it_once(api, submit):
    """A job's end is the `terminal_at` the API answers, not the time of the poll that saw it."""
    directory = submit("tm", per_call=2)
    ended, running = api.jobs_of("acme", "s-tm-0")
    api.set_status("acme", ended.job_id, "succeeded")
    ended.created_at, ended.terminal_at = CREATED, ENDED
    api.set_status("acme", running.job_id, "running")
    assert reconcile("tm", "--times", api=api) == 0
    assert reconcile("tm", "--times", api=api) == 0
    lines, _ = read(directory.ledger)
    seen = {x.job_id: x for x in lines if x.kind == "observation" and x.name == "job"}
    assert (seen[ended.job_id].created_at, seen[ended.job_id].terminal_at) == (CREATED, ENDED)
    assert seen[ended.job_id].ts > ENDED
    assert (seen[running.job_id].created_at, seen[running.job_id].terminal_at) == (None, None)
    assert api.calls["job"] == 1
