import pytest
from dsy_acceptance.clients import api
from dsy_acceptance.e2e import CONTROL_API, DISPATCH, TENANT
from dsy_faults.kube import KubeCluster

LIVE = ("test_engine.py", "test_control.py")


@pytest.fixture(scope="session")
def client() -> api.Api:
    return api.Api(DISPATCH, CONTROL_API, TENANT, 30.0)


@pytest.fixture(scope="session")
def cluster() -> KubeCluster:
    return KubeCluster()


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    """The folder above marks every test `failure`, which keeps it out of every tier. The tests of
    the scenario logic need no cluster and are not scenarios, so they take no marker: the hook of
    the folder above calls `add_marker` after this one, and these items ignore it."""
    for item in items:
        if "engines" in item.path.parts and item.path.name not in LIVE:
            item.add_marker = lambda *_args, **_kwargs: None
