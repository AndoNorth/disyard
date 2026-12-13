"""Duplicate mode: after the calls of a run, sends some of them again to check what the API
answers for a key it already holds.

`resend` sends a fraction of the earlier calls again unchanged, and every entry must answer
`duplicate` with the stored status. `conflict` sends entries of earlier calls again with another
seed, so the API must answer `rejected` with `KEY_CONFLICT` and leave the stored job alone.
Neither adds a job, so the ledger's accepted keys do not change. An answer that is not the
expected one is written as an `unexpected` note and listed in the result of the run.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from .arrival import PlannedCall
from .models import Duplicates, EntryLine
from .runner import Stop

MICROS = 1_000_000


@dataclass(frozen=True)
class Again:
    """A call that sends again what an earlier call sent: it keeps that call's batch key and
    indexes, has a call index of its own, and `expect` judges each answer, giving the difference
    when the answer is not the one the duplicate mode expects."""

    call_index: int
    conflict: bool
    expect: Callable[[EntryLine], str | None]


def resend_expect(entry: EntryLine) -> str | None:
    if entry.outcome != "duplicate":
        return f"resent, answered {entry.outcome}, expected duplicate"
    if not entry.status:
        return "resent, answered duplicate with no stored status"
    return None


def conflict_expect(entry: EntryLine) -> str | None:
    if entry.outcome != "rejected" or entry.reason != "KEY_CONFLICT":
        found = entry.reason or entry.outcome
        return f"sent with other parameters, answered {found}, expected rejected KEY_CONFLICT"
    return None


def spread(calls: Sequence[PlannedCall], count: int) -> list[PlannedCall]:
    """`count` of the calls, evenly spread and the same on every run."""
    count = min(count, len(calls))
    return [calls[i * len(calls) // count] for i in range(count)]


def plan(
    calls: Sequence[PlannedCall], duplicates: Duplicates
) -> list[tuple[PlannedCall, int, bool]]:
    """The calls to send again, each with how many of its first entries it carries and whether
    they carry other parameters: the resends first, then the conflicts."""
    again = [(c, c.entries, False) for c in spread(calls, round(duplicates.resend * len(calls)))]
    if calls and duplicates.conflict:
        touched = spread(calls, duplicates.conflict)
        share, extra = divmod(duplicates.conflict, len(touched))
        again += [(c, min(c.entries, share + (i < extra)), True) for i, c in enumerate(touched)]
    return again


def first_number(calls: Sequence[PlannedCall]) -> int:
    return max((c.call_index for c in calls), default=-1) + 1


def send_duplicates(
    submitter,
    calls: Sequence[PlannedCall],
    duplicates: Duplicates,
    begun: float,
    stop: Stop | None = None,
):
    """Sends the duplicate calls one after another, numbered after the run's own calls, and none
    once `stop` is set."""
    for number, (call, entries, conflict) in enumerate(
        plan(calls, duplicates), first_number(calls)
    ):
        if stop is not None and stop.is_set():
            return
        at = max(round((submitter.clock.now() - begun) * MICROS), 0)
        again = Again(number, conflict, conflict_expect if conflict else resend_expect)
        submitter.send(call, at, at, (0, entries - 1), again)
