"""The connection slots of appdb cover every client at its peak, with headroom."""

import re

import pytest
import yaml
from dsy_dispatchapi.limits import Limits


@pytest.fixture
def budget(root):
    return yaml.safe_load((root / "deploy/appdb/connections.yaml").read_text())


@pytest.fixture
def replicas(root):
    text = (root / "deploy/dispatchapi/Tiltfile.module").read_text()
    return int(re.search(r'"replicas": (\d+)', text).group(1))


def wanted(budget, replicas, limits=None):
    limits = limits or Limits()
    return (
        budget["superuser_reserved"]
        + sum(budget["clients"].values())
        + replicas * limits.connection_peak
    )


def test_every_client_at_its_peak_fits_with_headroom(budget, replicas):
    assert wanted(budget, replicas) + budget["headroom"] <= budget["max_connections"]


def test_the_budget_follows_the_replicas_and_the_limits(budget):
    assert wanted(budget, 1) < wanted(budget, 2)
    assert wanted(budget, 1, Limits(requests=32)) > wanted(budget, 1)
    assert wanted(budget, 1, Limits(reader_connections=16)) > wanted(budget, 1)


def test_the_pool_holds_fewer_connections_than_requests_in_flight():
    assert Limits().reader_connections < Limits().requests
