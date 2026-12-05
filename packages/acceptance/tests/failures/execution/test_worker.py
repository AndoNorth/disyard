"""The worker scenarios of the failure catalogue, each run by `just failures -k <id>` on the running
cluster under the cluster lock, and each ending in one record under the run folder.

Lower level proof of the recovery: the workflow suite of `just itest` for the retry and fencing
rules; these tests show them with a real pod deleted.
"""

from dsy_acceptance.failures.execution import worker


def test_worker_crash_hard():
    worker.crash("worker_crash_hard", worker.hard_delete, graceful=False, hard=True)


def test_worker_crash_graceful():
    worker.crash("worker_crash_graceful", worker.graceful_delete, graceful=True, hard=False)


def test_worker_restart():
    worker.crash("worker_restart", worker.rollout, graceful=True, hard=False)


def test_lost_completion():
    worker.lost_completion()
