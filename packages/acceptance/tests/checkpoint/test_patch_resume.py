"""The patch and resume scenario of lane E (spec 22, E.2), run by
`just checkpoint-e2e -k fail_at_97` on the running cluster."""

import pytest
from dsy_acceptance.checkpoint import TIMEOUT_METHOD, patch_resume

pytestmark = pytest.mark.e2e

# Two runs of a 10 minute job, the failed one twice for its retry, and the compile.
TIMEOUT_S = 7200


@pytest.mark.timeout(TIMEOUT_S, method=TIMEOUT_METHOD)
def test_fail_at_97():
    result = patch_resume.run()
    assert not result.failed, "; ".join(result.failed)
