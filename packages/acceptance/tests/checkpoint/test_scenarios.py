"""What the patch and corrupt head scenarios read off the platform."""

import json
from types import SimpleNamespace

from dsy_acceptance.checkpoint.corrupt_head import head_of
from dsy_acceptance.checkpoint.format_refused import refused
from dsy_acceptance.checkpoint.patch_resume import pause_reason


def paused(reason: str | None) -> SimpleNamespace:
    data = {} if reason is None else {"reason": reason}
    return SimpleNamespace(type="dev.dsy.job.paused.v1", body=json.dumps({"data": data}))


def test_the_pause_reason_is_the_newest_paused_events():
    events = [
        paused("operator"),
        SimpleNamespace(type="dev.dsy.job.resumed.v1", body="{}"),
        paused("retries-exhausted"),
    ]
    assert pause_reason(events) == "retries-exhausted"


def test_a_job_that_never_paused_or_paused_without_a_reason_has_none():
    assert pause_reason([]) is None
    assert pause_reason([paused(None)]) is None


def test_the_head_is_the_checkpoint_of_the_last_heartbeat():
    ref = {"uri": "s3://dsy-checkpoints/x/checkpoint.json"}
    assert head_of({"progress": 0.5, "checkpoint": ref}) == ref
    assert head_of({"progress": 0.0}) is None
    assert head_of(None) is None


def test_a_paused_job_shows_a_format_refusal_only_with_the_typed_reason():
    refusal = {"status": "paused", "detail": {"last_refusal": "CHECKPOINT_FORMAT_UNREADABLE"}}
    assert refused(refusal)
    assert not refused({"status": "paused", "detail": {"last_refusal": None}})
    assert not refused({"status": "paused"})
    assert not refused({**refusal, "status": "running"})
