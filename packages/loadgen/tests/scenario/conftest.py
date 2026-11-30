import copy
import socket
from pathlib import Path

import pytest
from dsy_loadgen.models import SCENARIO_SCHEMA
from dsy_loadgen.validate import check

ROOT = Path(__file__).resolve().parents[4]

BASE = {
    "schema": SCENARIO_SCHEMA,
    "name": "t",
    "seed": 1,
    "tenants": [{"name": "acme", "shape": "echo"}],
    "shapes": [{"name": "echo", "aggregate": "digest_list"}],
    "arrival": {"kind": "burst"},
    "jobs": 10,
}

LONG_SHAPE = {
    "name": "slow",
    "level": 1,
    "workload": "cpu_burn",
    "nominal_duration_s": 7200,
    "aggregate": "digest_list",
}


def scenario(**changes) -> dict:
    return {**copy.deepcopy(BASE), **changes}


def codes(document) -> list[str]:
    return [finding.code for finding in check(document)]


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("validate opened a socket")

    for name in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, name, refuse)
    for name in ("create_connection", "getaddrinfo", "gethostbyname"):
        monkeypatch.setattr(socket, name, refuse)
