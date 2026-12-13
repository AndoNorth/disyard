import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pytest


@pytest.fixture(autouse=True)
def _run_in_a_scratch_folder(tmp_path, monkeypatch):
    """The row writes its readings to the run folder, which the tests give as a relative path."""
    monkeypatch.chdir(tmp_path)
