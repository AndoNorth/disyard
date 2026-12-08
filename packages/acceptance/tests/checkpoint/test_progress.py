"""The loss rule of the worker kill: at most one interval plus one heartbeat period of a job's
progress (spec 22, section 4, E.1)."""

import json

from dsy_acceptance.checkpoint import INTERVAL_S, REAL_S
from dsy_acceptance.checkpoint.progress import (
    Loss,
    allowance,
    checkpoint_progress,
    heartbeat_period_s,
    heartbeat_progress,
)


def test_the_allowance_of_a_ten_minute_job_is_two_minutes_of_it():
    # contracts/temporal/pools.yaml gives the simulate pool a 60 s heartbeat.
    assert heartbeat_period_s() == 60.0
    assert allowance(INTERVAL_S, heartbeat_period_s(), REAL_S) == 0.2


def test_a_kill_that_resumed_below_the_allowance_is_a_loss_above_it():
    loss = Loss(at_kill=0.52, resumed=0.30)
    assert round(loss.lost, 2) == 0.22
    assert loss.lost > allowance(INTERVAL_S, heartbeat_period_s(), REAL_S)


def test_a_resume_past_the_kill_loses_nothing():
    assert Loss(at_kill=0.5, resumed=0.51).lost == 0.0


def test_the_progress_of_a_checkpoint_is_read_from_its_metadata():
    metadata = {
        "format_version": 1,
        "progress": 0.4,
        "wasm_sha256": "0" * 64,
        "path": "checkpoint.bin",
        "objects": [],
    }
    assert checkpoint_progress(json.dumps(metadata).encode()) == 0.4


def test_a_beat_before_the_guest_reports_has_no_progress():
    assert heartbeat_progress({"progress": None, "step": None, "steps": None}) is None
    assert heartbeat_progress(None) is None
    assert heartbeat_progress({"progress": 0.5, "step": 300, "steps": 600}) == 0.5
