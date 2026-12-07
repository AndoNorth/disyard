"""How long a paused job waits: its limit and its deadline.

Pure functions with no Temporal import, so the workflow and its tests share one rule.
"""

from collections.abc import Mapping
from datetime import datetime, timedelta

from dsy_jobdoc.plan_models import Plan

from .ready import States

# The seconds of a day, which a test of the workflow on a real server shortens, since that server
# has no skipped clock; the workflow reads it at each call.
DAY_S = 86_400
# One day under the 14 day expiry of the checkpoint bucket in contracts/state/retention.yaml, which
# a checkpoint must outlive; the day covers clock skew.
CEILING_DAYS = 13
# The reason of the failed end of a job that stayed paused to its deadline.
EXPIRED = "pause-expired"


def limit_s(plan: Plan) -> int:
    """The longest `run_timeout_s` of a checkpointed simulate task, within one day and the ceiling.

    The job document has no other expected-run field, so this stands in for the expected run.
    """
    longest = max(
        (t.run_timeout_s for t in plan.tasks if t.type == "simulate" and t.checkpoint), default=0
    )
    return min(max(longest, DAY_S), CEILING_DAYS * DAY_S)


def deadline(
    paused_at: datetime,
    limit: int,
    states: States,
    newest: Mapping[str, datetime],
) -> datetime:
    """The earlier of the pause plus the limit, and the ceiling after the oldest newest checkpoint
    among the paused tasks.

    A job drains its independent branches before it pauses, so a task that failed early holds a
    checkpoint that is older than the pause, and the bucket expires it by its own age.
    """
    ends = [paused_at + timedelta(seconds=limit)]
    ends += [
        at + timedelta(seconds=CEILING_DAYS * DAY_S)
        for tid, at in newest.items()
        if states.get(tid) == "paused"
    ]
    return min(ends)
