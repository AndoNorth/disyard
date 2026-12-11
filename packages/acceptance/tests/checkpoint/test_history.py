"""The attempts read from a Temporal history of a task that a worker kill interrupted: the history
events here are built the way the worker and the workflow write them."""

import json

from dsy_acceptance.checkpoint.history import attempts
from temporalio.api.common.v1 import Payload, Payloads
from temporalio.api.enums.v1 import TimeoutType
from temporalio.api.history.v1 import HistoryEvent

CHECKPOINT = {
    "uri": "s3://dsy-checkpoints/acme/b/j/1/sim/r0a1/3/checkpoint.json",
    "sha256": "a" * 64,
    "size": 300,
    "name": "checkpoint.json",
    "kind": "checkpoint",
    "producer": {"job": "0" * 8 + "-0000-0000-0000-" + "0" * 12, "task": "sim", "attempt": "r0a1"},
}


def payloads(document: dict | None) -> Payloads:
    if document is None:
        return Payloads()
    return Payloads(
        payloads=[Payload(metadata={"encoding": b"json/plain"}, data=json.dumps(document).encode())]
    )


def scheduled(event_id: int, task: str, attempt: int, resume: dict | None) -> HistoryEvent:
    request = {"taskid": task, "data": {"task_type": "simulate"}}
    if resume:
        request["data"]["resume_checkpoint"] = resume
    event = HistoryEvent(event_id=event_id)
    a = event.activity_task_scheduled_event_attributes
    a.activity_type.name = "run_task"
    a.input.CopyFrom(payloads({"request": request, "task_attempt": attempt, "resume_counter": 0}))
    return event


def started(event_id: int, scheduled_id: int, identity: str) -> HistoryEvent:
    event = HistoryEvent(event_id=event_id)
    event.activity_task_started_event_attributes.scheduled_event_id = scheduled_id
    event.activity_task_started_event_attributes.identity = identity
    return event


def test_a_hard_kill_shows_the_last_beat_and_the_checkpoint_of_the_resume():
    timed_out = HistoryEvent(event_id=4)
    a = timed_out.activity_task_timed_out_event_attributes
    a.scheduled_event_id = 1
    a.failure.timeout_failure_info.timeout_type = TimeoutType.TIMEOUT_TYPE_HEARTBEAT
    a.failure.timeout_failure_info.last_heartbeat_details.CopyFrom(
        payloads({"progress": 0.52, "step": 312, "steps": 600, "checkpoint": CHECKPOINT})
    )
    history = [
        scheduled(1, "sim", 1, None),
        started(2, 1, "1@simulate-worker-aaa"),
        scheduled(3, "build", 1, None),
        timed_out,
        scheduled(5, "sim", 2, CHECKPOINT),
        started(6, 5, "1@simulate-worker-bbb"),
    ]
    first, second = attempts(history, "sim")
    assert (first.number, first.pod, first.ended) == (
        1,
        "simulate-worker-aaa",
        "timed_out:TIMEOUT_TYPE_HEARTBEAT",
    )
    assert first.last_beat["progress"] == 0.52
    assert first.resumed_from is None
    assert (second.number, second.resumed_from, second.ended) == (2, CHECKPOINT, "open")


def test_a_graceful_delete_shows_the_checkpoint_the_attempt_handed_over():
    failed = HistoryEvent(event_id=4)
    a = failed.activity_task_failed_event_attributes
    a.scheduled_event_id = 1
    a.failure.application_failure_info.type = "worker_shutdown"
    a.failure.application_failure_info.details.CopyFrom(
        payloads({"reason": "worker_shutdown: sigterm", "checkpoint": CHECKPOINT})
    )
    first = attempts(
        [scheduled(1, "sim", 1, None), started(2, 1, "1@simulate-worker-aaa"), failed], "sim"
    )[0]
    assert first.ended == "failed:worker_shutdown"
    assert first.handed_over == CHECKPOINT
