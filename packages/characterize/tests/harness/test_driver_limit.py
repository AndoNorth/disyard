"""Which component the driver names for the first limit of a row.

Intent: a row reports the component that reached a limit (spec section 4, issue H.3). Postgres'
`memory.events` `max` counter rises as its page cache fills, so a stall of Temporal must not be
blamed on Postgres, which carries the same completed and in-flight counts.
"""

import json
from pathlib import Path

from dsy_characterize.harness.driver import _limit_of
from dsy_characterize.harness.limit import Sample

FIXTURES = Path(__file__).parent / "fixtures"


def series(name: str) -> list[Sample]:
    return [Sample(**s) for s in json.loads((FIXTURES / f"{name}.json").read_text())["samples"]]


def test_a_temporal_stall_is_not_blamed_on_postgres_page_cache():
    temporal = series("stalled")
    postgres = [
        Sample(
            s.t,
            s.completed,
            s.in_flight,
            memory_max=int(s.t) * 100,
            oom_killed=False,
            volumes_pct={"postgres_data": 46},
        )
        for s in temporal
    ]

    found = _limit_of(temporal, postgres)

    assert found is not None
    assert (found.component, found.signal) == ("temporal", "memory_stall")


def test_a_killed_postgres_names_postgres():
    healthy = series("healthy")
    postgres = [
        Sample(s.t, s.completed, s.in_flight, 0, oom_killed=s is healthy[-1]) for s in healthy
    ]

    found = _limit_of(healthy, postgres)

    assert found is not None
    assert (found.component, found.signal) == ("postgres", "oom_killed")
