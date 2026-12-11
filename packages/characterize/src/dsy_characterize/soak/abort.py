"""Why a soak run stops before its length: an abort is recorded as an infrastructure cause with its
evidence and never counted as a failure of the system under test."""

from collections.abc import Mapping


class SoakAbort(Exception):
    """The run cannot go on and says why. `evidence` is what the result's `abort.evidence` lists."""

    def __init__(self, evidence: list[str]):
        super().__init__("; ".join(evidence))
        self.evidence = evidence


def slot_drift(started: Mapping[str, int], now: Mapping[str, int]) -> list[str]:
    """The pools whose replica count is no longer the one read at the start. A run that changes its
    slot count mid-way measures two systems, so any change aborts it."""
    return [
        f"slots drifted: {pool} had {started.get(pool, 0)} at the start and {now.get(pool, 0)} now"
        for pool in sorted(set(started) | set(now))
        if started.get(pool, 0) != now.get(pool, 0)
    ]


def check_slots(started: Mapping[str, int], now: Mapping[str, int]) -> None:
    drift = slot_drift(started, now)
    if drift:
        raise SoakAbort(drift)
