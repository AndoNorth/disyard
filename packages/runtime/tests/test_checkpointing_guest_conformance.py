"""A guest that checkpoints follows contracts/checkpoint, whichever guest it is.

The same tests run against the fake and, once it is built, against the paced_sim component, so the
fake cannot drift from what a real guest does.
"""

import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
import yaml
from dsy_compile.build import build
from dsy_runtime.checkpoint_contract import check_stderr, parse_line
from dsy_runtime.command import CKPT, OUTPUT, RESUME, command
from dsy_runtime.contract import canonical
from dsy_runtime.run import copy_input, warm
from dsy_runtime.testing.checkpointing_guest import FakeCheckpointingGuest, GuestRun
from dsy_workloads import bundle

ROOT = Path(__file__).resolve().parents[3]
LAYOUT = yaml.safe_load((ROOT / "contracts/checkpoint/layout.yaml").read_text())
INTERVAL_S = 10
TOTAL = 100
MEMORY_MIB = 384
STOP_MARKER = ".stop"


class PacedSimComponent:
    """The built paced_sim component run by wasmtime, playing the worker as the fake's runner does.

    One simulated second stands for one step, and one interval of the test is `interval_s` steps
    at a pace of that many simulated seconds per real second, so a checkpoint every real second
    matches a checkpoint every `interval_s` steps of the fake.
    """

    def __init__(self, component: Path, cache: Path) -> None:
        self.component, self.cache = component, cache

    def run(self, interval_s, ckpt, resume=None, stop_after_lines=None) -> GuestRun:
        with tempfile.TemporaryDirectory(prefix="dsy-conformance-") as scratch:
            scratch = Path(scratch)
            params = {
                "args": {
                    "duty_pct": 1,
                    "heartbeat_every": 5,
                    "pace": interval_s,
                    "sim_seconds": TOTAL,
                },
                "checkpoint": {"interval_s": 1},
                "seed": 1,
                "workload": "paced_sim",
            }
            (scratch / "input.json").write_text(canonical(params))
            copy_input(scratch / "input.json", scratch)
            (scratch / OUTPUT).mkdir()
            (scratch / CKPT).symlink_to(ckpt)
            if resume is not None:
                (scratch / RESUME).symlink_to(resume)
            argv = command(
                self.component, scratch, MEMORY_MIB, 120, self.cache,
                checkpoint=True, resume=resume is not None,
            )  # fmt: skip
            process = subprocess.Popen(
                argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE, text=True,
            )  # fmt: skip
            lines, seen = [], 0
            for line in process.stderr:
                lines.append(line)
                seen += line.startswith("CHECKPOINT")
                if stop_after_lines is not None and seen == stop_after_lines:
                    (ckpt / STOP_MARKER).write_bytes(b"")
            if process.wait() != 0:
                raise RuntimeError("the guest exited with a failure: " + "".join(lines))
        last = json.loads([x for x in lines if x.startswith("CHECKPOINT")][-1].split(" ", 1)[1])
        stopped = (ckpt / STOP_MARKER).exists() and last["progress"] < 1
        return GuestRun("".join(lines), "stopped" if stopped else "ok")


@pytest.fixture(scope="module")
def component(tmp_path_factory) -> PacedSimComponent:
    work = tmp_path_factory.mktemp("paced-sim")
    declared = bundle.write(work, checkpoint_formats=bundle.CHECKPOINT_FORMATS)
    built = build(declared, "dsy_workloads.main", work / "built").component
    warm(built, work / "cache")
    return PacedSimComponent(built, work / "cache")


@pytest.fixture(params=["fake", "paced_sim"])
def guest(request):
    if request.param == "fake":
        return FakeCheckpointingGuest(TOTAL)
    return request.getfixturevalue("component")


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
    assert lines_of(resumed.stderr)[0].sequence == 1
    # A resumed attempt carries on from the stopped step instead of counting again from zero.
    assert lines_of(resumed.stderr)[0].progress > lines_of(stopped.stderr)[-1].progress
    assert lines_of(resumed.stderr)[-1].sha256 == lines_of(straight.stderr)[-1].sha256
