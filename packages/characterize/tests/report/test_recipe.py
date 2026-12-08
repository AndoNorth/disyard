"""`scripts/characterize.sh` as `just characterize` runs it, with no cluster up.

Intent (#1042): with no cluster the recipe exits 4 and names the endpoint with no traceback, an
unknown point exits 2, and `--list` prints every registered point. Usage is judged before the
cluster lock, so a mistyped point never waits behind another run.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from dsy_characterize.registry import REGISTRY

ROOT = Path(__file__).resolve().parents[4]
# Nothing listens on port 9; the dispatch API of a cluster is 18081.
NO_CLUSTER = "127.0.0.1:9"


def recipe(*args: str, **env: str) -> subprocess.CompletedProcess:
    base = {k: v for k, v in os.environ.items() if not k.startswith("DSY_")}
    return subprocess.run(
        [shutil.which("bash"), "scripts/characterize.sh", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**base, "DSY_CLUSTER_LOCK_HELD": "1", **env},
        timeout=120,
    )


def test_list_prints_every_registered_point():
    done = recipe("--list")
    assert (done.returncode, done.stdout.split()) == (0, sorted(REGISTRY))


@pytest.mark.parametrize("args", [["nothing_here"], ["throughput", "extra"], ["--repeats", "0"]])
def test_a_usage_error_exits_2_with_no_traceback(args):
    done = recipe(*args, DSY_LOAD_API=NO_CLUSTER)
    assert done.returncode == 2
    assert "usage: characterize" in done.stderr and "Traceback" not in done.stderr


def test_a_mistyped_point_does_not_wait_for_the_lock():
    done = recipe("nothing_here", DSY_CLUSTER_LOCK_HELD="", DSY_CLUSTER_LOCK_TIMEOUT="1")
    assert done.returncode == 2 and "refused" not in done.stderr


@pytest.mark.parametrize("args", [[], ["throughput"], ["--repeats", "1", "throughput"]])
def test_with_no_cluster_it_is_refused_naming_the_endpoint(args):
    done = recipe(*args, DSY_LOAD_API=f"{NO_CLUSTER},127.0.0.1:8")
    assert done.returncode == 4
    assert done.stderr.startswith(f"refused: http://{NO_CLUSTER}/readyz unreachable")
    assert "Traceback" not in done.stderr and done.stdout == ""
