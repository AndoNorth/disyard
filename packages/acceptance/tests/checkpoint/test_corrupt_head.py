"""The corrupt head scenario of lane E (spec 22, E.2), run by
`just checkpoint-e2e -k corrupt_head` on the running cluster."""

import pytest
from dsy_acceptance.checkpoint import TIMEOUT_METHOD, corrupt_head

pytestmark = pytest.mark.e2e

TIMEOUT_S = 3600


@pytest.mark.timeout(TIMEOUT_S, method=TIMEOUT_METHOD)
def test_corrupt_head():
    result = corrupt_head.run()
    assert not result.failed, "; ".join(result.failed)
