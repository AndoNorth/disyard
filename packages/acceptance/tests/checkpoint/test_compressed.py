"""The compressed run of lane E (spec 22, E.3), run by `just checkpoint-e2e -k compressed_30d` on
the running cluster."""

import pytest
from dsy_acceptance.checkpoint import TIMEOUT_METHOD, compressed

pytestmark = pytest.mark.e2e

# The line is an hour of run time, and the compile and the final reads sit outside it.
TIMEOUT_S = 2 * 3600


@pytest.mark.timeout(TIMEOUT_S, method=TIMEOUT_METHOD)
def test_compressed_30d():
    result = compressed.run()
    assert not result.failed, "; ".join(result.failed)
