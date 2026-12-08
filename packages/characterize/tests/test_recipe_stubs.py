"""`just soak` is a stub: it takes the cluster lock, exits 3 and names the issue that builds it."""

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_the_stub_exits_3_and_says_who_owns_it():
    base = {k: v for k, v in os.environ.items() if not k.startswith("DSY_")}
    result = subprocess.run(
        [shutil.which("bash"), "scripts/soak.sh"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**base, "DSY_CLUSTER_LOCK_HELD": "1"},
        timeout=60,
    )
    assert (result.returncode, result.stderr) == (3, "not implemented: owned by #1057\n")
