"""Every client of appdb at its peak holds its connections together, on the slots that appdb sets
from `connections.yaml`, and the logins of the headroom and the superuser still connect."""

from contextlib import ExitStack
from pathlib import Path

import psycopg
import pytest
import yaml
from dsy_dispatchapi.limits import Limits

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[4]
BUDGET = yaml.safe_load((ROOT / "deploy/appdb/connections.yaml").read_text())
MAX_CONNECTIONS = BUDGET["max_connections"]
REPLICAS = 1


def test_every_client_at_its_peak_connects_and_the_headroom_and_superuser_remain(logins, appdb):
    peak = sum(BUDGET["clients"].values()) + REPLICAS * Limits().connection_peak
    with ExitStack() as held:
        for _ in range(peak):
            held.enter_context(psycopg.connect(logins["dispatch"], autocommit=True))
        for _ in range(BUDGET["headroom"]):
            held.enter_context(psycopg.connect(logins["reader"], autocommit=True))
        with psycopg.connect(appdb, autocommit=True) as superuser:
            assert superuser.execute("SELECT 1").fetchone() == (1,)
