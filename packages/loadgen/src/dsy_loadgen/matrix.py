"""Scenario matrices: each entry of `points` is the scenario with a few parameters changed, and the
points run one after another over the same seed list.

A point restarts the job numbers at 0, so its jobs carry the seeds of every other point, and it
takes the next call ordinals of the run, so no two points share a batch key.
"""

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass, replace
from itertools import groupby

from .arrival import PlannedCall
from .arrival import plan as plan_calls
from .arrival import schedule as schedule_calls
from .models import Point, Scenario
from .verify import seed_of

# The seed of a job is a pure function of the scenario seed and its number, so the first jobs
# stand for the whole list.
SEED_PROBE = 1_000


@dataclass(frozen=True)
class MatrixPoint:
    name: str
    scenario: Scenario
    seed_digest: str


def seed_digest(seed: int) -> str:
    seeds = "".join(f"{seed_of(seed, n)}\n" for n in range(SEED_PROBE))
    return hashlib.sha256(seeds.encode()).hexdigest()


def overrides(point: Point, scenario: Scenario) -> list[str]:
    """The parameters of `point` that the arrival process of `scenario` has no place for."""
    kind = scenario.arrival.kind
    unused = []
    if point.rate_per_s is not None and kind != "steady":
        unused.append("rate_per_s")
    if point.entries_per_call is not None and kind not in ("steady", "ramp"):
        unused.append("entries_per_call")
    return unused


def derive(scenario: Scenario, point: Point) -> Scenario:
    """`scenario` with the parameters `point` gives, and no points of its own."""
    document = scenario.model_dump(mode="json", by_alias=True)
    document["points"] = []
    given = point.model_dump(exclude_none=True)
    for key in ("rate_per_s", "entries_per_call"):
        if key in given and key not in overrides(point, scenario):
            document["arrival"][key] = given[key]
    if "jobs" in given:
        document["jobs"] = given["jobs"]
    if "verify" in given:
        document["verify"] = given["verify"]
    for shape in document["shapes"]:
        if "nominal_duration_s" in given:
            shape["nominal_duration_s"] = given["nominal_duration_s"]
        if "variants" in given:
            shape["bundle"]["variants"] = given["variants"]
    return Scenario.model_validate(document)


def points(scenario: Scenario) -> list[MatrixPoint]:
    digest = seed_digest(scenario.seed)
    return [MatrixPoint(p.name, derive(scenario, p), digest) for p in scenario.points]


def plan(scenario: Scenario) -> list[PlannedCall]:
    """The calls of every point in turn. Each call carries its point's name and its ordinal in the
    run, and its offset counts from the start of its own point."""
    calls: list[PlannedCall] = []
    for point in points(scenario):
        calls += [
            replace(c, call_index=len(calls) + i, point=point.name)
            for i, c in enumerate(plan_calls(point.scenario))
        ]
    return calls


def in_turn(calls: Iterable[PlannedCall]) -> list[list[PlannedCall]]:
    """The calls split by point, in the order the points run, each of which is sent only once the
    one before it has been answered."""
    return [list(group) for _, group in groupby(calls, key=lambda c: c.point)]


def schedule(scenario: Scenario) -> tuple[list[str], str]:
    """The printed plan: one line per point when there are any, and the sha256 of those lines."""
    if not scenario.points:
        return schedule_calls(scenario)
    lines = []
    for point in points(scenario):
        body, digest = schedule_calls(point.scenario)
        totals = next(line for line in body if line.startswith("calls "))
        lines.append(f"point {point.name} {totals} seeds {point.seed_digest} sha256 {digest}")
    header = f"scenario {scenario.name} {scenario.arrival.kind} seed {scenario.seed}"
    digest = hashlib.sha256("".join(f"{x}\n" for x in [header, *lines]).encode()).hexdigest()
    return [header, *lines, f"sha256 {digest}"], digest
