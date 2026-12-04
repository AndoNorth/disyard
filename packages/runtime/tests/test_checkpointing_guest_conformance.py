"""A guest that checkpoints follows contracts/checkpoint, whichever guest it is.

The same tests run against the fake and, once lane G builds it, against the paced_sim component, so
the fake cannot drift from what a real guest does.
"""

import hashlib
import json
import shutil
from pathlib import Path

import pytest
import yaml
from dsy_runtime.checkpoint_contract import check_stderr, exit_classes, parse_line
from dsy_runtime.testing.checkpointing_guest import FakeCheckpointingGuest

ROOT = Path(__file__).resolve().parents[3]
LAYOUT = yaml.safe_load((ROOT / "contracts/checkpoint/layout.yaml").read_text())
INTERVAL_S = 10
TOTAL = 100


@pytest.fixture(params=["fake"])
def guest(request):
    return FakeCheckpointingGuest(TOTAL)


@pytest.fixture
def ckpt(tmp_path):
    path = tmp_path / "ckpt"
    path.mkdir()
    return path


def lines_of(stderr):
    return [parsed for line in stderr.splitlines() if (parsed := parse_line(line))]


def test_the_stderr_follows_the_contract_and_the_sequence_starts_at_1(guest, ckpt):
    run = guest.run(INTERVAL_S, ckpt)
    check_stderr(run.stderr)
    assert [line.sequence for line in lines_of(run.stderr)] == list(
        range(1, TOTAL // INTERVAL_S + 1)
    )


def test_the_last_line_names_the_file_it_describes(guest, ckpt):
    run = guest.run(INTERVAL_S, ckpt)
    last = lines_of(run.stderr)[-1]
    assert hashlib.sha256((ckpt / last.path).read_bytes()).hexdigest() == last.sha256
    assert last.progress == 1


def test_no_temp_file_stays_behind(guest, ckpt):
    guest.run(INTERVAL_S, ckpt)
    assert not [p for p in ckpt.iterdir() if p.name.endswith(LAYOUT["temp_suffix"])]


def test_a_stop_marker_ends_the_attempt_with_a_final_checkpoint_and_the_stopped_class(guest, ckpt):
    run = guest.run(INTERVAL_S, ckpt, stop_after_lines=2)
    assert run.exit_class == LAYOUT["stopped_exit_class"]
    assert run.exit_class in exit_classes()
    last = lines_of(run.stderr)[-1]
    assert 0.2 <= last.progress < 1
    assert hashlib.sha256((ckpt / last.path).read_bytes()).hexdigest() == last.sha256


def test_a_resumed_attempt_ends_with_the_result_of_an_uninterrupted_one(guest, ckpt, tmp_path):
    (tmp_path / "straight").mkdir()
    straight = guest.run(INTERVAL_S, tmp_path / "straight")
    stopped = guest.run(INTERVAL_S, ckpt, stop_after_lines=2)
    resume = tmp_path / "resume"
    shutil.copytree(ckpt, resume)
    resumed_ckpt = tmp_path / "second"
    resumed_ckpt.mkdir()
    resumed = guest.run(INTERVAL_S, resumed_ckpt, resume=resume)
    assert (stopped.exit_class, resumed.exit_class) == ("stopped", "ok")
    assert resumed.result == straight.result
    assert lines_of(resumed.stderr)[0].sequence == 1
    # A resumed attempt carries on from the stopped step instead of counting again from zero.
    assert lines_of(resumed.stderr)[0].progress > lines_of(stopped.stderr)[-1].progress
    final = lines_of(resumed.stderr)[-1]
    assert json.loads((resumed_ckpt / final.path).read_bytes()) == {"step": TOTAL}
