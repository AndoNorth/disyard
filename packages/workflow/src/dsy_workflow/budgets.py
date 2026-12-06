"""The failure budgets of one task: what is left of each, the checkpoints kept and the backoffs.

Pure functions with no Temporal import, so the workflow and its tests share one rule.
A budget counts the retries it still allows, so a task with a budget of n runs n + 1 attempts
charged to it, and the status query shows what is left.
"""

from dataclasses import dataclass, replace

from dsy_artifactclient.checkpoint import MIN_KEEP
from dsy_events.models import CheckpointReference
from dsy_jobdoc.plan_models import PlanTask

# Estimates: a weekly rollout and a node loss cost one each, and a permanently broken pool stops
# within about an hour of backoffs.
INFRA_RETRIES = 10
INFRA_BACKOFF_FIRST_S = 10
INFRA_BACKOFF_MAX_S = 600


@dataclass(frozen=True)
class Budgets:
    """What a task may still spend in this run, between two resumes.

    The infrastructure budget is the exception under the `checkpoint-infra-cap` marker: it survives
    a resume and is restored only by a new checkpoint.
    """

    # The plan's `retries` of the task at the start of the run.
    guest_left: int
    infra_left: int
    # The schedule-to-start timeouts that expired, each followed by a new placement.
    reschedules: int = 0
    # The `oom_killed` failures in a row, which a failure of any other class ends, except a
    # schedule-to-start timeout, whose attempt never ran.
    oom_streak: int = 0
    # Whether the one run in a larger memory class was taken.
    escalated: bool = False
    # Whether a lost cached component was already rebuilt.
    rebuilt: bool = False
    # The class of the last failure, or None before any.
    last_class: str | None = None
    # The checkpoints of the task, newest first, as many as the checkpoint client keeps.
    checkpoints: tuple[CheckpointReference, ...] = ()
    # The run time of the segments of a checkpointed task that ended on the stop marker, which a
    # resume starts over, so the whole run of `run_timeout_s` is counted within one run of the job.
    run_s: int = 0
    # Whether the fallback sent the task back to its start, so one more lost artifact before a
    # new checkpoint leaves nothing to fall back to.
    fell_to_start: bool = False
    # Whether the fallback found nothing left, which pauses the job with `checkpoint-lost`.
    checkpoint_lost: bool = False

    @property
    def checkpoint(self) -> CheckpointReference | None:
        """The checkpoint the next attempt starts from, or None to start from the beginning."""
        return self.checkpoints[0] if self.checkpoints else None

    @property
    def infra_used(self) -> int:
        return INFRA_RETRIES - self.infra_left


def fresh(task: PlanTask) -> Budgets:
    """The budgets of a task at the start of a job."""
    return Budgets(guest_left=task.retries, infra_left=INFRA_RETRIES)


def resumed(task: PlanTask, budgets: Budgets, *, keep_infra: bool = False) -> Budgets:
    """The budgets of a task after a resume: all fresh, and the checkpoints kept.

    With `keep_infra` the infrastructure budget stays as the run left it, so a crash loop that no
    resume gets past still ends, and only a new checkpoint restores it.
    """
    infra = budgets.infra_left if keep_infra else INFRA_RETRIES
    return replace(fresh(task), infra_left=infra, checkpoints=budgets.checkpoints)


def remember(
    budgets: Budgets,
    checkpoint: CheckpointReference | None,
    *,
    progress_restores_infra: bool = False,
) -> Budgets:
    """The budgets with a checkpoint the task reported at the head of the kept list.

    A reference already at the head is not kept twice, because heartbeats repeat the latest one.
    With `progress_restores_infra` a new checkpoint gives the infrastructure budget back, since
    only failures with no checkpoint between them count against its cap.
    """
    if checkpoint is None or budgets.checkpoint == checkpoint:
        return budgets
    kept = replace(
        budgets, checkpoints=(checkpoint, *budgets.checkpoints)[:MIN_KEEP], fell_to_start=False
    )
    return replace(kept, infra_left=INFRA_RETRIES) if progress_restores_infra else kept


def infra_backoff_s(used: int) -> int:
    """The wait before the retry that the `used`-th infrastructure failure gives: 10 s doubling to
    10 min."""
    return min(INFRA_BACKOFF_FIRST_S * 2 ** (used - 1), INFRA_BACKOFF_MAX_S)


def next_schedule_to_start_s(expired_s: int, ceiling_s: int) -> int:
    """The schedule-to-start timeout after one expired: doubled, up to the ceiling."""
    return min(expired_s * 2, ceiling_s)
