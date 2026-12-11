"""The guest that fails at 97 percent must fail there, after a checkpoint at least 0.96 into the
run, and the unedited library must finish (spec 22, E.2: resume from a checkpoint at progress at
least 0.96)."""

import json
import types
from pathlib import Path

import pytest
from dsy_acceptance.checkpoint.fixture import (
    FAIL_INTERVAL_S,
    MODULE,
    RESUME_FLOOR,
    fail_at_97,
)
from dsy_workloads import bundle

ARGS = {"sim_seconds": 600 * 10, "pace": 10, "duty_pct": 2, "heartbeat_every": 1}


def load(source: bytes):
    module = types.ModuleType("dsy_workloads.paced_sim_under_test")
    module.__package__ = "dsy_workloads"
    exec(compile(source, "paced_sim_under_test", "exec"), module.__dict__)
    return module


def run(source: bytes, tmp_path: Path, resume: str):
    now = [0.0]
    ckpt = tmp_path / "ckpt"
    ckpt.mkdir(exist_ok=True)
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)

    def sleep(seconds: float) -> None:
        now[0] += seconds

    return load(source).paced_sim(
        1,
        ARGS,
        out,
        interval_s=FAIL_INTERVAL_S,
        ckpt=str(ckpt),
        resume=resume,
        clock=lambda: now[0],
        sleep=sleep,
    )


def last_progress(stderr: str) -> float:
    """The progress of the last CHECKPOINT line the guest announced on stderr."""
    lines = [line for line in stderr.splitlines() if line.startswith("CHECKPOINT ")]
    return json.loads(lines[-1].removeprefix("CHECKPOINT "))["progress"]


def test_the_failing_guest_raises_at_97_after_a_checkpoint_past_the_floor(tmp_path, capsys):
    files = bundle.files("v", bundle.CHECKPOINT_FORMATS)
    fail_at_97(files)
    with pytest.raises(RuntimeError, match="97 percent"):
        run(files[MODULE], tmp_path, str(tmp_path / "none"))
    assert RESUME_FLOOR <= last_progress(capsys.readouterr().err) < 0.97


def test_the_unedited_library_runs_the_same_job_to_its_end(tmp_path, capsys):
    files = bundle.files("v", bundle.CHECKPOINT_FORMATS)
    assert run(files[MODULE], tmp_path, str(tmp_path / "none")) is False
    assert last_progress(capsys.readouterr().err) == 1.0


def test_an_edit_of_a_module_that_lost_its_anchor_is_refused():
    with pytest.raises(ValueError, match="no longer holds"):
        fail_at_97({MODULE: b"nothing to anchor on\n"})
