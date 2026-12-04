"""The recipe stub of lane 0: `just failures` exits 3 naming its owner, and a lock held by another
run is a refusal.
Lane R replaces the stub and these two tests with the real recipe's."""

import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
LOCK = "/tmp/dsy-cluster.lock"


def run(extra_env: dict[str, str]) -> subprocess.CompletedProcess:
    base = {k: v for k, v in os.environ.items() if not k.startswith("DSY_")}
    return subprocess.run(
        [shutil.which("bash"), "scripts/failures.sh"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**base, **extra_env},
        timeout=60,
    )


@pytest.mark.skipif(shutil.which("flock") is None, reason="flock is on the nix shell's path")
def test_the_stub_exits_3_and_names_the_lane_that_owns_it():
    result = run({"DSY_CLUSTER_LOCK_HELD": "1"})
    assert (result.returncode, result.stderr) == (3, "not implemented: owned by lane R\n")


@pytest.mark.skipif(shutil.which("flock") is None, reason="flock is on the nix shell's path")
def test_a_lock_held_by_another_process_is_a_refusal_with_no_traceback():
    holder = subprocess.Popen(
        ["flock", LOCK, "sleep", "30"],
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 10
        while subprocess.run(["flock", "-n", LOCK, "true"]).returncode == 0:
            assert time.monotonic() < deadline, "the holder never took the lock"
            time.sleep(0.05)
        result = run({"DSY_CLUSTER_LOCK_TIMEOUT": "1"})
    finally:
        holder.kill()
        holder.wait()
    assert result.returncode == 4
    assert result.stderr.strip() == "refused: could not take /tmp/dsy-cluster.lock in 1 s"
