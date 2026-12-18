"""The worker kill scenario of lane E (spec 22, E.1), run by `just checkpoint-e2e -k worker_kill`
on the running cluster."""

import pytest
from dsy_acceptance.checkpoint import TIMEOUT_METHOD, worker_kill

pytestmark = pytest.mark.e2e

# A job lasts 10 minutes, and a hard kill adds a heartbeat timeout and the work it repeats.
TIMEOUT_S = 3600


@pytest.mark.timeout(TIMEOUT_S, method=TIMEOUT_METHOD)
def test_worker_kill():
    result = worker_kill.run(graceful=False)
    assert not result.failed, "; ".join(result.failed)


@pytest.mark.timeout(TIMEOUT_S, method=TIMEOUT_METHOD)
def test_worker_kill_graceful():
    result = worker_kill.run(graceful=True)
    assert not result.failed, "; ".join(result.failed)
