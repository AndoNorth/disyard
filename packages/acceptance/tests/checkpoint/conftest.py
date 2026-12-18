"""The scenarios of this folder submit jobs to the running cluster, so they run only under the
cluster lock, which `just checkpoint-e2e` takes and announces in `DSY_CLUSTER_LOCK_HELD`. A pytest
run without that variable, such as a plain run over the package, skips each one before it starts,
so it puts no work on the cluster."""

import os

import pytest
from dsy_faults.docker import LOCK_ENV

REFUSED = "needs the cluster lock, run `just checkpoint-e2e`"


# tryfirst, so the skip comes before any fixture of the scenario is set up.
@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    if item.get_closest_marker("e2e") and not os.environ.get(LOCK_ENV):
        pytest.skip(REFUSED)
