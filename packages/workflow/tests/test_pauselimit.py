"""The pause limit and deadline of a job, at their real lengths: the rule of spec section 0.2,
which the workflow tests run on days of a few seconds."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml
from dsy_jobdoc.plan_models import Plan
from dsy_workflow import pauselimit

STATE = Path(__file__).resolve().parents[3] / "contracts" / "state"
DAY = timedelta(days=1)
PAUSED_AT = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)


def plan(*timeouts: tuple[str, bool, int]) -> Plan:
    """A plan of tasks given as (type, checkpoint, run_timeout_s)."""
    return Plan.model_validate(
        {
            "plan_version": 1,
            "profile": "permissive",
            "max_parallel": 8,
            "parameters": {},
            "tasks": [
                {
                    "id": f"t{n}",
                    "type": kind,
                    "pool": kind,
                    "depends_on": [],
                    "inputs": [],
                    "cpu_milli": 250,
                    "memory_mib": 384,
                    "run_timeout_s": seconds,
                    "retries": 0,
                    "checkpoint": checkpoint,
                    "allow_partial": False,
                    "params": {"workload": "pi", "args": {"n": 1000}, "seed": 7},
                }
                for n, (kind, checkpoint, seconds) in enumerate(timeouts)
            ],
        }
    )


@pytest.mark.parametrize(
    ("tasks", "limit"),
    [
        ([("simulate", True, 6 * 3600)], DAY),
        ([("simulate", True, 3 * 86_400)], 3 * DAY),
        ([("simulate", True, 20 * 86_400)], 13 * DAY),
        # Only a checkpointed simulate task sets the limit.
        ([("simulate", True, 2 * 86_400), ("simulate", False, 9 * 86_400)], 2 * DAY),
        ([("simulate", False, 9 * 86_400)], DAY),
    ],
)
def test_the_limit_is_the_longest_checkpointed_run_within_one_and_thirteen_days(tasks, limit):
    assert timedelta(seconds=pauselimit.limit_s(plan(*tasks))) == limit


def test_the_deadline_is_the_pause_plus_the_limit_without_a_checkpoint():
    assert pauselimit.deadline(PAUSED_AT, 3 * 86_400, {"t0": "paused"}, {}) == PAUSED_AT + 3 * DAY


def test_a_checkpoint_six_days_old_ends_the_job_seven_days_after_the_pause():
    newest = {"t0": PAUSED_AT - 6 * DAY}
    end = pauselimit.deadline(PAUSED_AT, 13 * 86_400, {"t0": "paused"}, newest)
    assert end == PAUSED_AT + 7 * DAY


def test_only_the_oldest_checkpoint_of_a_paused_task_counts():
    newest = {"t0": PAUSED_AT - 2 * DAY, "t1": PAUSED_AT - 5 * DAY, "t2": PAUSED_AT - 12 * DAY}
    states = {"t0": "paused", "t1": "paused", "t2": "succeeded"}
    assert pauselimit.deadline(PAUSED_AT, 13 * 86_400, states, newest) == PAUSED_AT + 8 * DAY


def test_the_ceiling_sits_one_day_under_the_checkpoint_expiry_of_the_state_contract():
    retention = yaml.safe_load((STATE / "retention.yaml").read_text())
    expiry = retention["windows"]["dsy-checkpoints"]["expire_after_days"]
    assert pauselimit.CEILING_DAYS + 1 == expiry
