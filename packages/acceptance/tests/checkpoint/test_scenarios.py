"""What the patch and corrupt head scenarios read off the platform."""

import json
from types import SimpleNamespace

from dsy_acceptance.checkpoint.corrupt_head import after_corrupt, head_of
from dsy_acceptance.checkpoint.format_refused import ran_no_guest, refused
from dsy_acceptance.checkpoint.history import Attempt
from dsy_acceptance.checkpoint.patch_resume import pause_reason

# The head of the first live corrupt head run, whose job ran in one segment.
HEAD = (
    "s3://dsy-checkpoints/e2e/a5b49325-785b-5301-abde-0762b666008f/"
    "292aadba-9e43-5285-ad6b-240d2a769f33/0/sim/r0a1/5/checkpoint.json"
)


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


def attempt(number: int, ended: str, resumed_from: str | None = None) -> Attempt:
    resumed = None if resumed_from is None else {"uri": resumed_from}
    return Attempt(number, 0, "simulate-worker-x", ended, resumed, None, None)


def test_the_fallback_is_the_attempt_after_the_one_that_found_the_head_corrupt():
    # The attempts of the first live run: the resume from the head is not the fallback, and with
    # no checkpoint before the head the fallback ran from the start.
    attempts = [
        attempt(1, "timed_out:TIMEOUT_TYPE_HEARTBEAT"),
        attempt(2, "failed:CHECKPOINT_CORRUPT", HEAD),
        attempt(3, "completed"),
    ]
    fallback = after_corrupt(attempts, HEAD)
    assert (fallback.number, fallback.resumed_from) == (3, None)


def test_in_segments_the_fallback_resumes_from_the_segment_end_before_the_head():
    # The attempts of the live run in 2 minute segments: each segment end is an attempt that
    # resumed from a checkpoint, so only the one after the corrupt head is the fallback.
    job = "e2e/9eedd054-4832-5755-b3aa-71e2943b0dbd/7de71ba6-5c2d-57ab-9885-fd0fb774b3cf/0/sim"
    first, second, head = (
        f"s3://dsy-checkpoints/{job}/{name}/checkpoint.json"
        for name in ("r0a1/3", "r0a2/3", "r0a3/1")
    )
    attempts = [
        attempt(1, "failed:stopped"),
        attempt(2, "failed:stopped", first),
        attempt(3, "timed_out:TIMEOUT_TYPE_HEARTBEAT", second),
        attempt(4, "failed:CHECKPOINT_CORRUPT", head),
        attempt(5, "failed:stopped", second),
        attempt(6, "failed:stopped", f"s3://dsy-checkpoints/{job}/r0a5/3/checkpoint.json"),
        attempt(7, "completed", f"s3://dsy-checkpoints/{job}/r0a6/3/checkpoint.json"),
    ]
    fallback = after_corrupt(attempts, head)
    assert (fallback.number, fallback.resumed_from) == (5, {"uri": second})


def test_a_resume_that_read_the_head_without_fault_has_no_fallback():
    attempts = [attempt(1, "timed_out:TIMEOUT_TYPE_HEARTBEAT"), attempt(2, "completed", HEAD)]
    assert after_corrupt(attempts, HEAD) is None


def test_a_refused_resume_runs_one_attempt_that_ends_at_the_format_check():
    # The attempt the refused resume of the first live format_refused run added.
    kept = (
        "s3://dsy-checkpoints/e2e/3c15a39f-9845-5312-a002-cc2ba5e107e0/"
        "f74aaf46-710e-59b4-94f3-3c384ca93a54/0/sim/r0a1/3/checkpoint.json"
    )
    refused_attempt = attempt(2, "failed:checkpoint_format_unreadable", kept)
    assert ran_no_guest([refused_attempt])
    assert not ran_no_guest([])
    assert not ran_no_guest([refused_attempt, attempt(3, "completed", kept)])
    assert not ran_no_guest([attempt(2, "completed", kept)])
