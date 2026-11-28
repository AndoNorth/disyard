"""A copy of the tree for the tests that change a preset, which parallel tests read as it is."""

import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def tree_copy(tmp_path):
    for path in ("deploy", "scripts/cluster", "scripts/lib", "scripts/verify/cluster/lib"):
        shutil.copytree(ROOT / path, tmp_path / path)
    # The scripts find their pinned tools through the flake next to them.
    for name in ("flake.nix", "flake.lock"):
        shutil.copy(ROOT / name, tmp_path)
    return tmp_path
