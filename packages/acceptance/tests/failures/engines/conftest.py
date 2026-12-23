import pytest
from dsy_acceptance.clients import api
from dsy_acceptance.e2e import CONTROL_API, DISPATCH, TENANT
from dsy_faults.kube import KubeCluster

OFFLINE = ("test_outage.py",)


@pytest.fixture(scope="session")
def client() -> api.Api:
    return api.Api(DISPATCH, CONTROL_API, TENANT, 30.0)


@pytest.fixture(scope="session")
def cluster() -> KubeCluster:
    return KubeCluster()


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    """The folder above marks every test `failure` but those of a `*_logic.py` module, which keeps
    the scenarios out of every tier. `test_outage.py` checks the outage verdicts against a fake
    cluster and is no scenario, so it takes no marker either: the hook of the folder above calls
    `add_marker` after this one, and its items ignore it."""
    for item in items:
        if "engines" in item.path.parts and item.path.name in OFFLINE:
            item.add_marker = lambda *_args, **_kwargs: None
