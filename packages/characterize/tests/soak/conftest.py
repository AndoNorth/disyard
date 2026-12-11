"""Recorded evidence for the runner's tests: the passing and failing fixtures of the criteria
lanes, joined into the one document an export holds."""

import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())["evidence"]


@pytest.fixture
def recorded():
    """`recorded(name)` is the evidence of one fixture, and `recorded.passing()` the evidence of
    all 15 criteria at once, each from its passing fixture."""

    def get(name: str) -> dict:
        return load(name)

    get.passing = lambda: {f"C{n}": load(f"c{n:02d}_pass") for n in range(1, 16)}
    return get
