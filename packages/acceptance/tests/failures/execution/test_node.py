"""The node loss scenario of the failure catalogue, run by `just failures -k node_loss` on the
running cluster under the cluster lock. On a preset with one simulate node it records
`not_reachable`."""

import pytest
from dsy_acceptance.failures.execution import node

# The scenario waits for a node's eviction grace and a pod start, beyond the default of the suite.
TIMEOUT_S = 3600


@pytest.mark.timeout(TIMEOUT_S)
def test_node_loss():
    node.node_loss()
