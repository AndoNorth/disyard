"""What the A.1 scenarios read from a job's events, on the rows of the two real runs kept in
`fixtures/` (issue #1026: the retries and their backoff, and one failed attempt with no loop).

The fixtures are the event rows and status of the jobs of a run of `just failures -k store_` on
preset ci.
"""

import copy
import json
from pathlib import Path

import pytest
from dsy_acceptance.failures.artifacts import events as ev
from dsy_eventstore import EventRow

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> tuple[list[EventRow], dict]:
    document = json.loads((FIXTURES / f"{name}.json").read_text())
    return [EventRow.model_validate(r) for r in document["events"]], document["status"]


@pytest.fixture
def down():
    return load("store_down")


@pytest.fixture
def corrupt():
    return load("store_corrupt")


def test_a_store_outage_shows_three_failed_attempts_of_the_simulate_and_the_seconds_between_them(
    down,
):
    rows, _ = down
    attempts = ev.failed_attempts(rows, "sim")
    assert [a.attempt for a in attempts] == [1, 2, 3]
    assert all(a.reason.startswith("STORE_UNAVAILABLE: ") for a in attempts)
    # 20:16:04.06, 20:16:25.63 and 20:16:51.51 in the event times of the run.
    assert ev.backoffs_s(attempts) == [21.6, 25.9]


def test_a_job_that_recovered_has_no_failure_reason_and_no_task_that_completed_twice(down):
    rows, status = down
    assert ev.job_reason(rows) is None
    assert ev.succeeded_twice(rows) == []
    assert ev.shared_result_keys(status) == []


def test_a_corrupt_input_fails_the_aggregate_once_with_its_class_and_never_starts_it_again(corrupt):
    rows, _ = corrupt
    attempts = ev.failed_attempts(rows, "agg")
    assert len(attempts) == 1
    assert attempts[0].reason.startswith("aggregate_input_corrupt: ARTIFACT_LOST: ")
    assert ev.started_attempts(rows, "agg") == 1
    assert ev.job_reason(rows) == "retries-exhausted: agg"


def test_a_task_that_succeeded_twice_is_named(down):
    rows, _ = down
    done = next(r for r in rows if r.type.endswith("task.succeeded.v1") and r.task_id == "sim")
    again = done.model_copy(update={"event_id": done.event_id + "x"})
    assert ev.succeeded_twice([*rows, again]) == ["sim"]


def test_two_references_to_one_result_object_are_named(down):
    _, status = down
    doubled = copy.deepcopy(status)
    doubled["results"].append(doubled["results"][1])
    assert ev.shared_result_keys(doubled) == [status["results"][1]["uri"]]
