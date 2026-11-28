"""The `FakeObs` fixture."""

import pytest
from dsy_obs.testing import FakeObs


@pytest.fixture
def fake():
    with FakeObs() as obs:
        yield obs
