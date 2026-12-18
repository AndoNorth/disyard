"""The format refusal scenario of lane E (spec 22, E.2), run by
`just checkpoint-e2e -k format_refused` on the running cluster."""

import pytest
from dsy_acceptance.checkpoint import TIMEOUT_METHOD, format_refused

pytestmark = pytest.mark.e2e

# One run of a 10 minute job and the compile, with the waits of a pause and two resumes.
TIMEOUT_S = 3600


@pytest.mark.timeout(TIMEOUT_S, method=TIMEOUT_METHOD)
def test_format_refused():
    result = format_refused.run()
    assert not result.failed, "; ".join(result.failed)
