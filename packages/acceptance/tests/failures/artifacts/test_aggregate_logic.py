"""What the aggregate scenarios read from a job's events, on the rows of two real runs kept in
`fixtures/`, and that the heavy result stays under the staging cap of its kind.

The fixtures are the event rows and status of jobs of a run of `just failures -k <id>` on
preset ci.
"""

import io
import json
from pathlib import Path

import yaml
from dsy_acceptance.failures.artifacts import events as ev
from dsy_acceptance.failures.artifacts import heavy_result
from dsy_eventstore import EventRow
from dsy_faults.bounds import REPO_ROOT
from dsy_kernel import writer

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> list[EventRow]:
    document = json.loads((FIXTURES / f"{name}.json").read_text())
    return [EventRow.model_validate(r) for r in document["events"]]


def test_a_lost_input_fails_the_aggregate_once_with_the_corruption_class_after_one_more_fetch():
    rows = load("aggregate_input_lost")
    failed = ev.failed_attempts(rows, "agg")
    assert [a.attempt for a in failed] == [1]
    assert failed[0].reason.startswith("aggregate_input_corrupt: ARTIFACT_LOST: result of task")
    assert "after one more fetch" in failed[0].reason
    assert ev.started_attempts(rows, "agg") == 1
    assert ev.succeeded_twice(rows) == []
    assert ev.job_reason(rows).startswith("retries-exhausted: agg")


def test_a_deleted_aggregate_worker_ends_its_attempt_by_heartbeat_and_the_aggregate_runs_again():
    rows = load("aggregate_killed")
    failed = ev.failed_attempts(rows, "agg")
    assert [(a.attempt, a.reason) for a in failed] == [
        (1, "heartbeat_timeout: activity Heartbeat timeout")
    ]
    assert ev.started_attempts(rows, "agg") == 2
    assert len(ev.finished(rows, "agg")) == 1
    assert ev.job_reason(rows) is None


def test_the_heavy_result_is_under_the_staging_cap_of_a_result_and_not_far_under():
    staging = yaml.safe_load((REPO_ROOT / "contracts/artifact/staging.yaml").read_text())
    cap = staging["kind_caps"]["result"]
    sink = io.BytesIO()
    rows = ({"step": i, "value": i * 0.5} for i in range(heavy_result.ROWS))
    writer.write(sink, 7, [{"id": heavy_result.BLOCK, "kind": "series", "rows": rows}])
    assert 0.9 * cap < sink.tell() < cap
