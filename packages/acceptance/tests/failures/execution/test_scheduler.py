"""The scheduler scenarios of the failure catalogue, each run by `just failures -k <id>` on the
running cluster under the cluster lock."""

import pytest
from dsy_acceptance.failures.execution import scheduler

# A scenario waits for a restarted pod or a drained queue, beyond the default of the suite.
TIMEOUT_S = 3600


@pytest.mark.timeout(TIMEOUT_S)
def test_scheduler_restart():
    scheduler.scheduler_restart()


@pytest.mark.timeout(TIMEOUT_S)
def test_flood():
    scheduler.flood()
