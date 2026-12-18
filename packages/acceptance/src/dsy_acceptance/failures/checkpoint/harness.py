"""What a checkpoint scenario writes into its record: the invariants read from the platform after
the run, and the progress a kill lost in seconds, so the record's `over` flag compares it with the
bound of the entry."""

import re
import time
from collections.abc import Callable, Sequence

from ...checkpoint import REAL_S
from ...checkpoint.worker_kill import Result
from ...clients import postgres
from ..execution.surfaces import Job, Surfaces, live
from ..execution.worker import Outcome, accepted_attempt, entry_of, finish

LOSS = "ckpt_loss_within_interval"
# The words of the loss expectations of the checkpoint scenarios, which answer `LOSS` by verdict.
LOSS_WORDS = ("one interval plus one heartbeat period", "loses no progress")
_LOST = re.compile(r"^(?:largest lost progress|lost) (\d+(?:\.\d+)?)")


def lost_progress(lines: Sequence[str]) -> float | None:
    """The largest progress a scenario's own lines report lost, None when they report none."""
    found = [float(m[1]) for line in lines if (m := _LOST.match(line))]
    return max(found) if found else None


def loss_held(failed: Sequence[str]) -> bool:
    return not any(word in miss for miss in failed for word in LOSS_WORDS)


def held(
    status: str,
    executions: int,
    succeeded_events: int,
    accepted: str | None,
    last_completed: str | None,
    attempt_dirs: set[str],
) -> dict[str, bool]:
    """The three job invariants from what the platform shows of one job.

    A checkpointed task ends in several attempts, so a double completion is told by the workflow
    execution and the job.succeeded event, and the result belongs to the last attempt that
    completed."""
    return {
        "no_job_lost": status == "succeeded",
        "no_job_doubled": executions == 1 and succeeded_events == 1,
        "outputs_per_attempt": accepted is not None
        and accepted == last_completed
        and accepted in attempt_dirs,
    }


def read_held(surfaces: Surfaces, job_id: str) -> dict[str, bool]:
    row = postgres.job(surfaces.conn, job_id)
    job = Job(job_id, "", row, row.tenant)
    attempts = surfaces.attempts(job)
    done = [a for a in attempts if a.ended == "completed"]
    return held(
        surfaces.status(job)["status"],
        surfaces.executions(job),
        len([e for e in surfaces.events(job) if e.type.endswith(".job.succeeded.v1")]),
        accepted_attempt(surfaces, job),
        done[-1].identity if done else None,
        {k.split("/")[-2] for k in surfaces.objects_of(job)},
    )


def job_of(lines: Sequence[str]) -> str | None:
    """The id a scenario names in its first `job <id>` line."""
    return next((line.split(" ", 1)[1] for line in lines if line.startswith("job ")), None)


def record_result(scenario_id: str, run: Callable[[], Result], real_s: float = REAL_S) -> None:
    """Runs one of #18's scenarios and writes its record: its verdict is the scenario's own, its
    invariants come from the platform, and `recovery_s` is the largest loss it reported."""
    began = time.monotonic()
    entry = entry_of(scenario_id)
    out = Outcome()
    try:
        result = run()
    except Exception as error:
        out.failed.append(f"the scenario raised {type(error).__name__}: {error}")
        result = Result()
    out.lines.extend(result.lines)
    out.failed.extend(result.failed)
    job_id = job_of(result.lines)
    if job_id is None:
        out.held = {name: False for name in entry.invariants if name != LOSS}
    else:
        with live() as surfaces:
            out.held = read_held(surfaces, job_id)
    out.held[LOSS] = loss_held(result.failed)
    out.held = {name: out.held[name] for name in entry.invariants}
    lost = lost_progress(result.lines)
    out.recovery_s = None if lost is None else lost * real_s
    finish(entry, out, began)
