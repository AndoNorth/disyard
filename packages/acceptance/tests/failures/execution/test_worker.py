"""The worker scenarios of the failure catalogue, each run by `just failures -k <id>` on the running
cluster under the cluster lock, and each ending in one record under the run folder.

Lower level proof of the recovery: the workflow suite of `just itest` for the retry and fencing
rules; these tests show them with a real pod deleted.
"""

import pytest
from dsy_acceptance.failures.execution import worker

# A scenario waits for a heartbeat timeout and a restarted pod, beyond the default of the suite.
TIMEOUT_S = 1800


@pytest.mark.timeout(TIMEOUT_S)
def test_worker_crash_hard():
    worker.crash("worker_crash_hard", worker.hard_delete, graceful=False, hard=True)


@pytest.mark.timeout(TIMEOUT_S)
def test_worker_crash_graceful():
    worker.crash("worker_crash_graceful", worker.graceful_delete, graceful=True, hard=False)


@pytest.mark.timeout(TIMEOUT_S)
def test_worker_restart():
    worker.crash("worker_restart", worker.rollout, graceful=True, hard=False)


@pytest.mark.timeout(TIMEOUT_S)
def test_lost_completion():
    worker.lost_completion()
