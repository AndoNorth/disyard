"""paced_sim ends a stopped and restarted run with the digest of an uninterrupted one, and stops on
the marker with a last checkpoint at the progress where it stopped (issue #987)."""

import json
import shutil

import pytest
from dsy_kernel.digest import digest
from dsy_kernel.expected import expected_blocks, expected_digest
from dsy_kernel.reader import read
from dsy_runtime.checkpoint_parser import parse_line
from dsy_workloads import paced_sim

SEEDS = [0, 1, 7, 42, 2**40 + 3]
ARGS = {"sim_seconds": 1000, "pace": 100, "duty_pct": 2, "heartbeat_every": 3}
INTERVAL_S = 3
STOP_AT = 0.4


class Clock:
    """A clock that only the run's sleeps move, so a run takes no real time."""

    def __init__(self, on_sleep=None):
        self.now = 0.0
        self.sleeps = 0
        self.on_sleep = on_sleep

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        self.sleeps += 1
        if self.on_sleep:
            self.on_sleep(self.sleeps)


def dirs(tmp_path, name):
    base = tmp_path / name
    (base / "ckpt").mkdir(parents=True)
    (base / "out").mkdir()
    return base


def run(base, seed, args=ARGS, resume=None, stop_after_sleeps=None, interval=INTERVAL_S):
    ckpt = base / "ckpt"
    clock = Clock()
    if stop_after_sleeps is not None:
        clock.on_sleep = lambda n: (ckpt / ".stop").touch() if n == stop_after_sleeps else None
    return paced_sim.paced_sim(
        seed,
        args,
        base / "out",
        interval,
        ckpt=str(ckpt),
        resume=str(resume or base / "no-resume"),
        clock=clock,
        sleep=clock.sleep,
    )


def result_digest(base, seed):
    with (base / "out/results.xml").open("rb") as source:
        document = read(source)
    return digest(seed, document["blocks"])


def lines(stderr):
    return [parsed for line in stderr.splitlines() if (parsed := parse_line(line))]


@pytest.mark.parametrize("seed", SEEDS)
def test_a_run_stopped_at_40_percent_and_resumed_ends_with_the_digest_of_a_straight_run(
    seed, tmp_path, capfd
):
    straight = dirs(tmp_path, "straight")
    assert run(straight, seed) is False
    assert result_digest(straight, seed) == expected_digest("paced_sim", seed, ARGS)
    capfd.readouterr()

    first = dirs(tmp_path, "first")
    assert run(first, seed, stop_after_sleeps=4) is True
    assert not (first / "out/results.xml").exists()
    resume = tmp_path / "resume"
    shutil.copytree(first / "ckpt", resume, ignore=shutil.ignore_patterns(".stop"))
    capfd.readouterr()

    second = dirs(tmp_path, "second")
    assert run(second, seed, resume=resume) is False
    assert result_digest(second, seed) == result_digest(straight, seed)
    resumed_lines = lines(capfd.readouterr().err)
    assert resumed_lines[0].sequence == 1
    assert resumed_lines[0].progress > STOP_AT


@pytest.mark.parametrize("seed", SEEDS)
def test_the_marker_stops_the_run_with_a_final_checkpoint_at_the_progress_of_the_stop(
    seed, tmp_path, capfd
):
    base = dirs(tmp_path, "stopped")
    assert run(base, seed, stop_after_sleeps=4) is True
    last = lines(capfd.readouterr().err)[-1]
    assert last.progress == STOP_AT
    saved = json.loads((base / "ckpt" / last.path).read_bytes())
    assert saved["second"] == STOP_AT * ARGS["sim_seconds"]


def test_a_run_without_an_interval_writes_no_checkpoint(tmp_path, capfd):
    base = dirs(tmp_path, "plain")
    assert run(base, 5, interval=None) is False
    assert not [line for line in capfd.readouterr().err.splitlines() if "CHECKPOINT" in line]
    assert list((base / "ckpt").iterdir()) == []
    assert result_digest(base, 5) == expected_digest("paced_sim", 5, ARGS)


def test_the_result_does_not_depend_on_the_pace(tmp_path):
    slow, fast = dirs(tmp_path, "slow"), dirs(tmp_path, "fast")
    run(slow, 9, ARGS | {"pace": 10})
    run(fast, 9, ARGS | {"pace": 1000})
    assert result_digest(slow, 9) == result_digest(fast, 9)


def test_the_duty_percent_is_an_integer_below_5(tmp_path):
    for bad in (0, 5, True, 1.5):
        with pytest.raises(ValueError, match="duty_pct"):
            run(dirs(tmp_path, f"bad-{bad}"), 1, ARGS | {"duty_pct": bad})


def test_the_expected_blocks_of_the_kernel_hold_one_digest_row():
    blocks = expected_blocks("paced_sim", 3, ARGS)
    assert [b["id"] for b in blocks] == ["result"]
    assert len(blocks[0]["rows"]) == 1 and len(blocks[0]["rows"][0]["value"]) == 8
