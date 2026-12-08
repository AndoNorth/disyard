import json
from pathlib import Path

import pytest
from dsy_characterize.model import Report

VECTORS = Path(__file__).resolve().parents[4] / "contracts/baseline/vectors/report"


def load(relative: str) -> Report:
    return Report.model_validate(json.loads((VECTORS / relative).read_text()))


@pytest.fixture
def vectors() -> Path:
    return VECTORS


@pytest.fixture
def load_report():
    return load


@pytest.fixture
def baseline() -> Report:
    """A committed valid baseline of the soak preset on host class wsl-8c-19g."""
    return load("valid/baseline-three-repeats.json")
