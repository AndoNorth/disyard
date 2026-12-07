"""The memory scenarios of the failure catalogue, each run by `just failures -k <id>` on the running
cluster under the cluster lock."""

import pytest
from dsy_acceptance.failures.execution import memory

# memory_pending waits out a schedule-to-start timeout of 1,800 s and a doubled one behind it.
TIMEOUT_S = 10800


@pytest.mark.timeout(TIMEOUT_S)
def test_memory_unschedulable():
    memory.memory_unschedulable()


@pytest.mark.timeout(TIMEOUT_S)
def test_memory_pending():
    memory.memory_pending()


@pytest.mark.timeout(TIMEOUT_S)
def test_memory_oom():
    memory.memory_oom()
