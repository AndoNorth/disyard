"""The budgets of one task: their start, a resume, the kept checkpoints and the backoffs."""

from dataclasses import replace

from dsy_events.models import CheckpointReference
from dsy_jobdoc.plan_models import Plan
from dsy_workflow.activities.plan import limits
from dsy_workflow.budgets import (
    INFRA_RETRIES,
    fresh,
    infra_backoff_s,
    next_schedule_to_start_s,
    remember,
    resumed,
)
from dsy_workflow.contract import pools
from dsy_workflow.failures import Failure, decide

LIMITS = limits().profiles["ci"]
JOB = "0b7e3f4a-5c6d-4e8f-9a0b-1c2d3e4f5a6b"


def task(retries: int):
    return Plan.model_validate(
        {
            "plan_version": 1,
            "profile": "ci",
            "max_parallel": 1,
            "parameters": {},
            "tasks": [
                {
                    "id": "sim",
                    "type": "simulate",
                    "pool": "simulate",
                    "depends_on": [],
                    "inputs": [],
                    "cpu_milli": 250,
                    "memory_mib": 384,
                    "run_timeout_s": 60,
                    "retries": retries,
                    "checkpoint": True,
                    "allow_partial": False,
                    "params": {"workload": "pi", "seed": 1},
                }
            ],
        }
    ).tasks[0]


def checkpoint(attempt: int) -> CheckpointReference:
    return CheckpointReference(
        uri=f"s3://dsy-checkpoints/acme/b/{JOB}/7/sim/r0a{attempt}/0/checkpoint.json",
        sha256=f"{attempt:064x}",
        size=1,
        name="checkpoint.json",
        kind="checkpoint",
        producer={"job": JOB, "task": "sim", "attempt": f"r0a{attempt}"},
    )


def test_fresh_budgets_from_plan_retries():
    b = fresh(task(3))
    assert (b.guest_left, b.infra_left, b.reschedules, b.checkpoint) == (3, INFRA_RETRIES, 0, None)


def test_remember_keeps_two_newest_first():
    b = fresh(task(0))
    for attempt in (1, 2, 2, 3):
        b = remember(b, checkpoint(attempt))
    assert b.checkpoints == (checkpoint(3), checkpoint(2))
    assert remember(b, None) is b


def test_resume_refreshes_budgets_and_keeps_checkpoints():
    t = task(2)
    spent = replace(
        remember(fresh(t), checkpoint(1)),
        guest_left=0,
        infra_left=0,
        reschedules=4,
        oom_streak=1,
        escalated=True,
        rebuilt=True,
        last_class="timeout",
    )
    assert resumed(t, spent) == replace(fresh(t), checkpoints=(checkpoint(1),))


def test_resume_keeps_the_infrastructure_counter_when_asked():
    t = task(2)
    spent = replace(fresh(t), guest_left=0, infra_left=3)
    kept = resumed(t, spent, keep_infra=True)
    assert (kept.guest_left, kept.infra_left) == (2, 3)


def failure(attempt: int | None) -> Failure:
    return Failure("host_error", checkpoint=None if attempt is None else checkpoint(attempt))


def run_failures(attempts, b=None, *, patched=True):
    """The decision after each failure, each carrying the checkpoint number or None."""
    t = task(0)
    b = b or fresh(t)
    seen = []
    for attempt in attempts:
        d = decide(failure(attempt), t, b, LIMITS, progress_restores_infra=patched)
        seen.append(d)
        b = d.budgets
    return seen


def test_thirty_infrastructure_failures_each_after_a_checkpoint_leave_the_cap_unspent():
    decisions = run_failures(range(1, 31))
    assert {d.kind for d in decisions} == {"retry"}
    assert {d.budgets.infra_left for d in decisions} == {INFRA_RETRIES - 1}


def test_eleven_infrastructure_failures_with_no_checkpoint_end_the_task():
    decisions = run_failures([None] * (INFRA_RETRIES + 1))
    assert [d.kind for d in decisions] == ["retry"] * INFRA_RETRIES + ["end"]


def test_backoff_after_a_failure_that_follows_a_checkpoint_is_the_first_step_every_time():
    decisions = run_failures(range(1, 6))
    assert [d.backoff_s for d in decisions] == [10] * 5


def test_failures_without_checkpoints_before_progress_start_over_once_one_arrives():
    decisions = run_failures([None] * 6 + [1] + [None] * 2)
    assert [d.backoff_s for d in decisions][5:] == [320, 10, 20, 40]


def test_unpatched_histories_keep_counting_every_failure():
    decisions = run_failures(range(1, INFRA_RETRIES + 2), patched=False)
    assert decisions[-1].kind == "end"


def test_resume_resets_guest_and_not_infrastructure_while_a_checkpoint_restores_it():
    t = task(2)
    stuck = run_failures([None] * 4)[-1].budgets
    after = resumed(t, replace(stuck, guest_left=0), keep_infra=True)
    assert (after.guest_left, after.infra_left) == (2, INFRA_RETRIES - 4)
    restored = run_failures([1], after)[0].budgets
    assert restored.infra_left == INFRA_RETRIES - 1


def test_infra_backoff_doubles_to_ten_minutes():
    waits = [infra_backoff_s(used) for used in range(1, INFRA_RETRIES + 1)]
    assert waits == [10, 20, 40, 80, 160, 320, 600, 600, 600, 600]


def test_schedule_to_start_doubles_to_ceiling():
    table = pools()
    timeout = table.pools["simulate"].schedule_to_start_s
    seen = []
    for _ in range(7):
        timeout = next_schedule_to_start_s(timeout, table.schedule_to_start_ceiling_s)
        seen.append(timeout)
    assert seen == [3600, 7200, 14400, 28800, 43200, 43200, 43200]
