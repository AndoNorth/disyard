"""The rate of one call through the submit route on a local Postgres and SeaweedFS, with no broker.

It asserts nothing about the rate and prints it, so that a change to the submit path can be
compared before and after: `pytest packages/dispatchapi -m slow -k submit_rate -s`. The entry count
comes from `SUBMIT_RATE_ENTRIES`.
"""

import json
import os
import time

import pytest

pytestmark = [pytest.mark.slow, pytest.mark.pair]


@pytest.mark.timeout(1800)
def test_submit_rate(make_submit, call, entries, template, db):
    count = int(os.environ.get("SUBMIT_RATE_ENTRIES", "10000"))
    head = json.dumps({"batch_key": "rate", "template": template}).encode() + b"\n"
    body = head + b"".join(entries(count))
    start = time.perf_counter()
    answers = call(make_submit(), body)
    took = time.perf_counter() - start
    assert answers[-1]["summary"]["accepted"] == count
    print(f"\nsubmit_rate: {count} entries in {took:.2f} s, {count / took:.0f} entries per second")
