"""Reads of a job's event rows that the artifact scenarios judge their runs by."""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from ...e2e.negatives import name_of


@dataclass(frozen=True)
class Attempt:
    task: str
    attempt: int
    at: datetime
    reason: str


def failed_attempts(events: Sequence, task: str | None = None) -> list[Attempt]:
    """Each `task.attempt.failed` of the task (of every task when none is given), in order, with
    the reason it wrote."""
    found = []
    for row in events:
        if name_of(row.type) != "task.attempt.failed" or (task and row.task_id != task):
            continue
        data = json.loads(row.body).get("data", {})
        found.append(Attempt(row.task_id, row.attempt, row.event_time, data.get("reason") or ""))
    return found


def started_attempts(events: Sequence, task: str) -> int:
    return sum(1 for r in events if name_of(r.type) == "task.started" and r.task_id == task)


def succeeded_twice(events: Sequence) -> list[str]:
    """The tasks that wrote `task.succeeded` more than once: a task completed twice."""
    seen: dict[str, int] = {}
    for row in events:
        if name_of(row.type) == "task.succeeded":
            seen[row.task_id] = seen.get(row.task_id, 0) + 1
    return sorted(task for task, count in seen.items() if count > 1)


def backoffs_s(attempts: Sequence[Attempt]) -> list[float]:
    """The seconds between each failed attempt of a task and the next one, so the backoff the
    workflow applied is read from the events and not assumed."""
    ordered = sorted(attempts, key=lambda a: a.at)
    return [
        round((b.at - a.at).total_seconds(), 1) for a, b in zip(ordered, ordered[1:], strict=False)
    ]


def job_reason(events: Sequence) -> str | None:
    for row in events:
        if name_of(row.type) == "job.failed":
            return json.loads(row.body).get("data", {}).get("reason")
    return None


def shared_result_keys(status: dict) -> list[str]:
    """Result objects that two references name, which would mean two attempts wrote one key."""
    uris = [r["uri"] for r in status.get("results", [])]
    return sorted({u for u in uris if uris.count(u) > 1})


def started_at(events: Sequence, task: str, attempt: int) -> datetime | None:
    for row in events:
        if name_of(row.type) == "task.started" and row.task_id == task and row.attempt == attempt:
            return row.event_time
    return None


def finished(events: Sequence, task: str) -> list[datetime]:
    """When the task wrote `task.succeeded`, once per execution that completed."""
    return [
        r.event_time for r in events if name_of(r.type) == "task.succeeded" and r.task_id == task
    ]


def cache_hits(events: Sequence, task: str) -> int:
    """How often the task was skipped because its compile cache entry was found."""
    return sum(
        1
        for r in events
        if name_of(r.type) == "task.skipped"
        and r.task_id == task
        and json.loads(r.body).get("data", {}).get("reason") == "compile-cache-hit"
    )
