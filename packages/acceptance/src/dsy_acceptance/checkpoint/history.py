"""What Temporal's history shows of the attempts of a task: the checkpoint each resumed from, the
last heartbeat that arrived before an attempt was lost, and the checkpoint a shutting down attempt
handed over."""

import json
from collections.abc import Iterable
from dataclasses import dataclass

from temporalio.api.common.v1 import Payloads
from temporalio.api.enums.v1 import TimeoutType
from temporalio.api.history.v1 import HistoryEvent


@dataclass(frozen=True)
class Attempt:
    """One run_task activity of the task."""

    number: int
    resume_counter: int
    pod: str | None
    ended: str
    # The checkpoint the attempt was asked to resume from, None for a start from the beginning.
    resumed_from: dict | None
    # The last heartbeat details Temporal held when a timeout ended the attempt.
    last_beat: dict | None
    # The checkpoint of the failure details of an attempt that ended in a failure it reported.
    handed_over: dict | None


def _json(payloads: Payloads) -> dict | None:
    if not payloads.payloads:
        return None
    return json.loads(payloads.payloads[0].data)


def attempts(events: Iterable[HistoryEvent], task: str) -> list[Attempt]:
    """Every run_task activity of `task` in the order Temporal scheduled it."""
    scheduled: dict[int, tuple[int, int, dict | None]] = {}
    started: dict[int, str] = {}
    ended: dict[int, str] = {}
    beats: dict[int, dict | None] = {}
    handed: dict[int, dict | None] = {}
    for event in events:
        if event.HasField("activity_task_scheduled_event_attributes"):
            a = event.activity_task_scheduled_event_attributes
            if a.activity_type.name != "run_task":
                continue
            payload = json.loads(a.input.payloads[0].data)
            request = payload["request"]
            if request["taskid"] == task:
                scheduled[event.event_id] = (
                    payload.get("task_attempt", 0),
                    payload.get("resume_counter", 0),
                    request["data"].get("resume_checkpoint"),
                )
        elif event.HasField("activity_task_started_event_attributes"):
            a = event.activity_task_started_event_attributes
            started[a.scheduled_event_id] = a.identity
        elif event.HasField("activity_task_completed_event_attributes"):
            ended[event.activity_task_completed_event_attributes.scheduled_event_id] = "completed"
        elif event.HasField("activity_task_timed_out_event_attributes"):
            a = event.activity_task_timed_out_event_attributes
            info = a.failure.timeout_failure_info
            ended[a.scheduled_event_id] = "timed_out:" + TimeoutType.Name(info.timeout_type)
            beats[a.scheduled_event_id] = _json(info.last_heartbeat_details)
        elif event.HasField("activity_task_failed_event_attributes"):
            a = event.activity_task_failed_event_attributes
            info = a.failure.application_failure_info
            ended[a.scheduled_event_id] = f"failed:{info.type}"
            details = _json(info.details)
            handed[a.scheduled_event_id] = details.get("checkpoint") if details else None
    return [
        Attempt(
            number,
            resume,
            started[sid].partition("@")[2] if sid in started else None,
            ended.get(sid, "open"),
            resumed,
            beats.get(sid),
            handed.get(sid),
        )
        for sid, (number, resume, resumed) in sorted(scheduled.items())
    ]
