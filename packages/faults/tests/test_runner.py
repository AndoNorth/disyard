"""`just failures -k` picks catalogue ids as the contract says.

Intent: issue #1013, R.1 acceptance: a selector that matches nothing exits 2, and a prefix with a
trailing underscore picks every id that has it.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from dsy_faults.runner import NoMatch, catalogue, select

ROOT = Path(__file__).resolve().parents[3]


def test_an_id_picks_one_entry_and_a_trailing_underscore_picks_its_prefix():
    entries = catalogue()
    assert [e.id for e in select(entries, ["flood"])] == ["flood"]
    picked = [e.id for e in select(entries, ["worker_crash_"])]
    assert picked == [e.id for e in entries if e.id.startswith("worker_crash_")]
    assert len(picked) >= 2


def test_a_selector_that_matches_nothing_is_refused():
    with pytest.raises(NoMatch, match="nothing_here"):
        select(catalogue(), ["nothing_here"])


def test_the_recipe_exits_2_for_a_selector_that_matches_nothing_before_it_looks_for_a_cluster():
    base = {k: v for k, v in os.environ.items() if not k.startswith("DSY_")}
    result = subprocess.run(
        [shutil.which("bash"), "scripts/failures.sh", "-k", "nothing_here"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**base, "DSY_CLUSTER_LOCK_TIMEOUT": "1"},
        timeout=120,
    )
    assert result.returncode == 2
    assert "nothing_here" in result.stderr
    assert "Traceback" not in result.stderr
