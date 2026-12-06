"""Fixtures of the artifact scenarios: the API of the e2e tenant, the event rows of a job, the
cluster the injections go through, and the unit tests of this folder leaving the `failure` marker
that the folder above gives to every test."""

import sys
from collections.abc import Callable, Iterator

import psycopg
import pytest
from dsy_acceptance.clients import api, postgres
from dsy_acceptance.e2e import CONTROL_API, DISPATCH, TENANT
from dsy_acceptance.smoke import forwarded
from dsy_clusterkit import INFRA
from dsy_faults.kube import KubeCluster

CALL_S = 30.0
CANCEL_S = 5.0


def pytest_itemcollected(item):
    """The conftest above marks every test of the folder `failure` in its own modifyitems hook, and
    the marker selection runs before any hook of this folder can take it off again. So a test of a
    `*_logic.py` module, which reads recorded events and needs no cluster, refuses the marker as
    it is collected and stays in the unit tier."""
    if item.path.name.endswith("_logic.py"):
        add = item.add_marker
        item.add_marker = lambda mark, append=True: (
            None if getattr(mark, "name", mark) == "failure" else add(mark, append)
        )


@pytest.fixture(scope="session")
def client() -> api.Api:
    return api.Api(DISPATCH, CONTROL_API, TENANT, CALL_S)


@pytest.fixture(scope="session")
def database() -> Iterator[psycopg.Connection]:
    """A read-only connection to the application database, held for the session."""
    with forwarded(INFRA, "pod/appdb-0", 5432) as address, postgres.connect(address) as conn:
        yield conn


@pytest.fixture(scope="session")
def events(database) -> Callable[[str], list]:
    """The event rows of a job."""
    return lambda job_id: postgres.events(database, job_id)


@pytest.fixture(scope="session")
def cluster() -> KubeCluster:
    return KubeCluster()


@pytest.fixture
def batches() -> Iterator[Callable[[], str]]:
    """A fresh batch key per call; the batches are cancelled when the test ends, so a job that a
    failed run left behind does not hold the pools into the next scenario."""
    keys: list[str] = []

    def fresh() -> str:
        keys.append(api.batch_key("artifacts"))
        return keys[-1]

    yield fresh
    short = api.Api(DISPATCH, CONTROL_API, TENANT, CANCEL_S)
    for key in keys:
        try:
            short.cancel_batch(key, "failure scenario ended")
        except Exception as error:
            print(f"cleanup: the cancel of batch {key} failed: {error}", file=sys.stderr)
