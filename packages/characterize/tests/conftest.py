import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
BASELINE = ROOT / "contracts/baseline"


@pytest.fixture
def check_baseline():
    """Runs contracts/baseline/check.sh, the loader a writer runs on what it produced."""

    def run(path: Path, kind: str | None = None) -> subprocess.CompletedProcess:
        args = [shutil.which("bash"), str(BASELINE / "check.sh"), str(path)]
        return subprocess.run(
            [*args, *(["--as", kind] if kind else [])], capture_output=True, text=True, timeout=120
        )

    return run
