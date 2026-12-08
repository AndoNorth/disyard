"""Which component the driver names for the first limit of a row.

Intent: a row reports the component that reached a limit (spec section 4, issue H.3), so a kill
or a full volume of Postgres is named even while Temporal is healthy.
"""

import json
from pathlib import Path

from dsy_characterize.harness.driver import _limit_of
from dsy_characterize.harness.limit import Sample

FIXTURES = Path(__file__).parent / "fixtures"


def series(name: str) -> list[Sample]:
    return [Sample(**s) for s in json.loads((FIXTURES / f"{name}.json").read_text())["samples"]]


def test_a_full_postgres_volume_names_the_volume():
    temporal = series("healthy")
    postgres = series("disk_full")[: len(temporal)]

    found = _limit_of(temporal, postgres)

    assert found is not None
    assert (found.component, found.signal) == ("postgres_data", "disk_full")


def test_a_killed_postgres_names_postgres():
    healthy = series("healthy")
    postgres = [
        Sample(s.t, s.completed, s.in_flight, 0, oom_killed=s is healthy[-1]) for s in healthy
    ]

    found = _limit_of(healthy, postgres)

    assert found is not None
    assert (found.component, found.signal) == ("postgres", "oom_killed")
