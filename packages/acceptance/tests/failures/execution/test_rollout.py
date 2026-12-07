"""The rollout scenarios of the failure catalogue, each run by `just failures -k <id>` on the
running cluster under the cluster lock.

The workflow worker scenario builds the image of this tree as a second build, which takes minutes
beyond a default test.
"""

import pytest
from dsy_acceptance.failures.execution import rollout

TIMEOUT_S = 3600


@pytest.mark.timeout(TIMEOUT_S)
def test_rollout_workflow_worker():
    rollout.rollout_workflow_worker()


@pytest.mark.timeout(TIMEOUT_S)
def test_rollout_pool_worker():
    rollout.rollout_pool_worker()
