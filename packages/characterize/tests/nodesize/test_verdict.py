"""The acceptance rules of issue N.1: a row that neither completes nor stalls, or that has both a
`first_limit` and a completed status, fails the issue; a stalled row records the job count where
the stall began and its first limit.

The samples are the recorded stalled run of the harness (tests/harness/fixtures/stalled.json).
"""

import json
from pathlib import Path

from dsy_characterize.harness.driver import RowResult, _limit_of
from dsy_characterize.harness.limit import Limit, Sample
from dsy_characterize.nodesize.rows import by_id
from dsy_characterize.nodesize.run import problems, stall_began_at

FIXTURE = Path(__file__).parents[1] / "harness/fixtures/stalled.json"


def result_of(spec_id: str, result: str, limit: Limit | None, samples: list[Sample]) -> RowResult:
    spec = by_id(spec_id)
    return RowResult(
        variant=spec.variant, limits=spec.limits, jobs=100_000, result=result,
        started=0, completed=samples[-1].completed if samples else 0, failed=0,
        in_flight_at_end=0, max_in_flight=100, doubled=0, elapsed_s=samples[-1].t if samples else 0,
        first_limit=limit, peak_memory_mib={"temporal": 0.0, "postgres": 0.0},
        peak_disk_mib={"postgres": 0.0}, temporal_samples=samples, postgres_samples=[],
        latencies_s=[],
    )  # fmt: skip


def stalled_samples() -> list[Sample]:
    return [Sample(**s) for s in json.loads(FIXTURE.read_text())["samples"]]


def test_a_stalled_row_has_its_stall_start_before_the_detection_and_passes():
    samples = stalled_samples()
    limit = _limit_of(samples, [])
    assert limit is not None and limit.signal == "memory_stall"
    result = result_of("default-2g", "stalled", limit, samples)

    began = stall_began_at(result)

    first_rise = next(s for s in samples if s.memory_max > 0)
    assert began == first_rise.completed
    assert began < result.completed
    assert problems(by_id("default-2g"), result) == []


def test_a_row_that_neither_completes_nor_stalls_fails():
    result = result_of("default-2g", "aborted", None, stalled_samples()[:5])

    assert problems(by_id("default-2g"), result) == [
        "default-2g ended at the time cap neither completed nor stalled"
    ]


def test_a_completed_row_with_a_first_limit_fails():
    result = result_of(
        "capped-2g", "completed", Limit("temporal", "memory_stall", 100.0), stalled_samples()[:5]
    )

    assert problems(by_id("capped-2g"), result) == [
        "capped-2g is completed and also names a first limit"
    ]


def test_a_row_that_did_not_run_is_recorded_not_failed():
    assert problems(by_id("default-4g"), None) == []
