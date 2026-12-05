import pytest
from dsy_acceptance.clients import api
from dsy_acceptance.e2e import CONTROL_API, DISPATCH, TENANT
from dsy_faults.kube import KubeCluster


@pytest.fixture(scope="session")
def client() -> api.Api:
    return api.Api(DISPATCH, CONTROL_API, TENANT, 30.0)


@pytest.fixture(scope="session")
def cluster() -> KubeCluster:
    return KubeCluster()
