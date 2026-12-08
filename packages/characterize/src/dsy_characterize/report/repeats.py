"""Repeats of one point: the median run, the spread and the noise flag.

Each run of a point yields the measurements of `Point.measure`. The first measurement of a point
is its primary one, the figure the point exists to show, and a run is compared with the others by
its `p50`. The run with the median primary value is the one the report keeps; the spread is the
range of the primary values over that median, in percent.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from ..model import Flag, Measurement, Repeats

# The rule of contracts/baseline: `repeats.noisy` is true exactly when the spread is over this.
NOISE_PCT = 10.0


class RepeatError(Exception):
    """Runs that cannot be compared: none, a run with no measurement, or different measurements."""


@dataclass(frozen=True)
class Summary:
    repeats: Repeats
    flags: list[Flag]
    median: list[Measurement]


def summarize(runs: Sequence[Sequence[Measurement]]) -> Summary:
    """The repeats of a point from its runs, in the order they ran.

    A single run has the `single_run` flag and no spread. With an even number of runs the lower of
    the two middle runs is kept, so the choice is a run that happened and never a blend."""
    if not runs:
        raise RepeatError("a point with no run has no report")
    names = [[m.name for m in run] for run in runs]
    if not names[0]:
        raise RepeatError("a run with no measurement has no primary measurement")
    if any(n != names[0] for n in names):
        raise RepeatError(f"the runs measured different things: {names}")

    primary = [run[0].p50 for run in runs]
    if len(runs) == 1:
        return Summary(
            Repeats(runs=1, median_run=1, spread_pct=0.0, noisy=False),
            ["single_run"],
            list(runs[0]),
        )

    order = sorted(range(len(runs)), key=lambda i: (primary[i], i))
    median = order[(len(runs) - 1) // 2]
    middle = primary[median]
    span = max(primary) - min(primary)
    if middle == 0 and span:
        raise RepeatError(
            f"{names[0][0]}: the median p50 is 0, so a spread of {span} has no percentage"
        )
    spread = span / abs(middle) * 100 if span else 0.0
    return Summary(
        Repeats(runs=len(runs), median_run=median + 1, spread_pct=spread, noisy=spread > NOISE_PCT),
        [],
        list(runs[median]),
    )
