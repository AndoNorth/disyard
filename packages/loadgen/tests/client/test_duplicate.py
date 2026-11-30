"""Duplicate mode against the fake dispatch API: a resend answers `duplicate` for every entry, a
conflict answers `KEY_CONFLICT`, and neither adds a job."""

from collections import Counter

import pytest
from dsy_loadgen.arrival import PlannedCall
from dsy_loadgen.client import batch_key, execute
from dsy_loadgen.duplicate import conflict_expect, plan, resend_expect
from dsy_loadgen.ledger import RunDir, read
from dsy_loadgen.models import Duplicates, EntryLine
from dsy_loadgen.testing import FakeApi

from .conftest import scenario

RUN = "r1"
STEADY = {"kind": "steady", "rate_per_s": 500, "entries_per_call": 4, "process": "fixed"}


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path / "state"))


def run(sc, api, **kwargs):
    return execute(sc, RUN, api.dispatch_endpoint, RunDir(RUN), backoff_s=(0.01,) * 5, **kwargs)


def entries():
    return [x for x in read(RunDir(RUN).ledger)[0] if x.kind == "entry"]


def calls(sizes):
    return [PlannedCall(i, "acme", "acme", 0, n, 0, 0) for i, n in enumerate(sizes)]


def entry(outcome, reason=None, status=None):
    return EntryLine.model_validate(
        {
            "kind": "entry", "ts": "2026-01-01T00:00:00Z", "run_id": RUN, "call_id": "0",
            "batch_key": "b", "index": 0, "key": "b/0", "outcome": outcome, "reason": reason,
            "status": status,
        }
    )  # fmt: skip


def test_a_resend_of_2000_entries_records_2000_duplicates_and_no_new_job_id(state):
    sc = scenario(jobs=2000, duplicates={"resend": 1.0})
    with FakeApi() as api:
        result = run(sc, api)
        jobs = set(api._jobs)
    found = entries()
    first, again = found[:2000], found[2000:]
    assert [e.outcome for e in first] == ["accepted"] * 2000
    assert [e.outcome for e in again] == ["duplicate"] * 2000
    assert all(e.status for e in again)
    assert {e.job_id for e in again} == {e.job_id for e in first}
    assert len(jobs) == 2000
    assert result.mismatches == []


def test_a_resend_is_a_request_of_its_own_on_the_key_of_the_first(state):
    sc = scenario(jobs=3, duplicates={"resend": 1.0})
    with FakeApi() as api:
        run(sc, api)
    requests = [x for x in read(RunDir(RUN).ledger)[0] if x.kind == "request"]
    assert [r.call_index for r in requests] == [0, 1]
    assert {r.batch_key for r in requests} == {batch_key("t", RUN, 0)}


def test_a_conflict_is_rejected_with_key_conflict_and_adds_nothing_accepted(state):
    sc = scenario(jobs=10, duplicates={"conflict": 3})
    with FakeApi() as api:
        result = run(sc, api)
        before = {k: v.fingerprint for k, v in api._jobs.items()}
    found = entries()
    assert Counter(e.outcome for e in found) == {"accepted": 10, "rejected": 3}
    rejected = [e for e in found if e.outcome == "rejected"]
    assert {e.reason for e in rejected} == {"KEY_CONFLICT"}
    accepted = {e.key for e in found if e.outcome == "accepted"}
    assert len(accepted) == 10 and {e.key for e in rejected} <= accepted
    assert len(before) == 10
    assert result.mismatches == []


def test_resends_and_conflicts_spread_over_the_calls_of_a_steady_run(state):
    sc = scenario(jobs=40, arrival=STEADY, duplicates={"resend": 0.5, "conflict": 4})
    with FakeApi() as api:
        run(sc, api)
    found = entries()
    assert Counter(e.outcome for e in found) == {"accepted": 40, "duplicate": 20, "rejected": 4}
    assert len({e.batch_key for e in found if e.outcome == "rejected"}) == 4


def test_an_answer_that_is_not_the_expected_one_is_an_unexpected_note(state):
    sc = scenario(jobs=3, duplicates={"resend": 1.0, "conflict": 1})
    with FakeApi(null=True) as api:
        result = run(sc, api)
    assert len(result.mismatches) == 4
    assert "expected duplicate" in result.mismatches[0]
    assert "expected rejected KEY_CONFLICT" in result.mismatches[-1]
    notes = [x.text for x in read(RunDir(RUN).ledger)[0] if x.kind == "note"]
    assert [n for n in notes if n.startswith("unexpected: ")] == [
        f"unexpected: {m}" for m in result.mismatches
    ]


def test_no_duplicates_sends_nothing_more(state):
    sc = scenario(jobs=5)
    with FakeApi() as api:
        run(sc, api)
        assert api.calls["submit"] == 1


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (entry("duplicate", status="running"), None),
        (entry("duplicate"), "no stored status"),
        (entry("accepted"), "answered accepted"),
    ],
)
def test_resend_expectation(answer, expected):
    found = resend_expect(answer)
    assert (found is None) if expected is None else (expected in found)


def test_conflict_expectation():
    assert conflict_expect(entry("rejected", "KEY_CONFLICT")) is None
    assert "INVALID_PARAMS" in conflict_expect(entry("rejected", "INVALID_PARAMS"))
    assert "accepted" in conflict_expect(entry("accepted"))


def test_plan_spreads_resends_and_gives_each_conflict_one_entry():
    planned = plan(calls([5] * 10), Duplicates(resend=0.3, conflict=4))
    resent = [c.call_index for c, _, conflict in planned if not conflict]
    conflicts = [(c.call_index, n) for c, n, conflict in planned if conflict]
    assert resent == [0, 3, 6]
    assert conflicts == [(0, 1), (2, 1), (5, 1), (7, 1)]


def test_plan_puts_many_conflicts_on_few_calls_and_caps_at_the_size_of_a_call():
    planned = plan(calls([2, 5]), Duplicates(conflict=7))
    assert [(c.call_index, n) for c, n, _ in planned] == [(0, 2), (1, 3)]
    assert plan([], Duplicates(resend=1.0, conflict=3)) == []
