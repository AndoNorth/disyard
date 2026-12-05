"""`just failures` is a stub: it exits 3 and names its owner."""

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_the_stub_exits_3_and_says_who_owns_it():
    base = {k: v for k, v in os.environ.items() if not k.startswith("DSY_")}
    result = subprocess.run(
        [shutil.which("bash"), "scripts/failures.sh"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**base, "DSY_CLUSTER_LOCK_HELD": "1"},
        timeout=60,
    )
    assert (result.returncode, result.stderr) == (3, "not implemented: owned by #1013\n")
