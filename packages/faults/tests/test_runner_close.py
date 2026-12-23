"""`just failures` closes the batches a scenario's test submitted however that test ends, and a
stopped run closes them before it exits.

Intent: after any scenario of the catalogue, pass or fail, no job it submitted is still open, so
`just failures` runs the whole catalogue without a cancel by hand. A run stopped on the ci preset
left its scenario's job running.
"""

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest

KEY = "e2e-b3c2fe587dce"
# The runner with two catalogue entries whose tests are the files below, and its close replaced by
# one that prints the batches noted for the scenario when the runner closes them.
DRIVER = """
import sys
from pathlib import Path

from dsy_faults import batches, runner

tests = Path(sys.argv[1])
model = runner.catalogue()[0]
runner.catalogue = lambda: [
    model.model_copy(update={"id": i, "test": str(tests / f"test_{i}.py"), "obs": False})
    for i in ("first", "second")
]


def close_noted(scenario_id, directory):
    noted = batches.noted(batches.notes(directory, scenario_id))
    print("closed", scenario_id, *(b.key for b in noted), flush=True)
    return True


runner.close_noted = close_noted
sys.exit(runner.main(["run", *sys.argv[2:]]))
"""
TEST = """
import os
import signal
import time

import pytest
from dsy_faults import batches


{mark}
@pytest.mark.failure
def test_scenario():
    batches.note("e2e", "{batch}")
    {end}
"""
ENDS = {
    "passes": ("", "pass"),
    "fails": ("", "assert False, 'the platform broke'"),
    # pytest-timeout's thread method ends the process with os._exit, so no finally of the test runs.
    "times_out": ("@pytest.mark.timeout(1)", "time.sleep(60)"),
    "is_killed": ("", "os.kill(os.getpid(), signal.SIGKILL)"),
}


def run(tmp_path: Path, first_end: tuple[str, str], *selectors: str) -> subprocess.CompletedProcess:
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\nmarkers =\n    failure\ntimeout_method = thread\n"
    )
    mark, end = first_end
    (tmp_path / "test_first.py").write_text(TEST.format(mark=mark, batch=KEY, end=end))
    (tmp_path / "test_second.py").write_text(TEST.format(mark="", batch="e2e-5d0c1a9e7b42", end=""))
    (tmp_path / "driver.py").write_text(DRIVER)
    return subprocess.run(
        [sys.executable, str(tmp_path / "driver.py"), str(tmp_path), *selectors],
        env={**os.environ, "DSY_FAILURES_RUN_DIR": str(tmp_path / "run")},
        capture_output=True,
        text=True,
        timeout=120,
        start_new_session=True,
    )


@pytest.mark.parametrize("end", ENDS)
def test_the_batches_a_test_noted_are_closed_however_the_test_ends(tmp_path, end):
    result = run(tmp_path, ENDS[end], "-k", "first")

    closed = [line for line in result.stdout.splitlines() if line.startswith("closed")]
    assert closed == [f"closed first {KEY}"], result.stdout + result.stderr


def test_a_stop_closes_the_batches_of_the_running_test_then_exits_with_no_further_scenario(
    tmp_path,
):
    # A stop from a terminal or a supervisor reaches the whole process group, the test included.
    stop = ("", "os.killpg(os.getpgid(0), signal.SIGTERM); time.sleep(60)")

    result = run(tmp_path, stop)

    assert result.returncode == 128 + signal.SIGTERM, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    assert "stopped by SIGTERM: closing the batches of first, then exiting" in lines
    assert [line for line in lines if line.startswith("closed")] == [f"closed first {KEY}"]
