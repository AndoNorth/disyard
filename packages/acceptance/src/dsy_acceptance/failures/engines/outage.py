"""One engine outage run: jobs are held at their simulate task, an engine is scaled to zero for a
length derived from the heartbeat timeout and scaled back, and the jobs are read against what the
platform promises.

The run takes its surfaces as a `Platform`, so the verdicts run against fakes and the live test
wires the cluster in. The lengths and the bound come from the catalogue entry, never from a number
here.
"""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, Protocol

from dsy_faults import Cluster, DeadlineExceeded, Observation, State
from dsy_faults.bounds import bound_s, resolve
from dsy_faults.scenario import Entry
from dsy_keys import attempt_identity

SIM = "sim"
STORM = "DsyHeartbeatTimeoutStorm"
# The outage of a scenario is a fraction of the heartbeat timeout below it and a multiple above it.
FRACTION = {"short": 0.5, "long": 2.0}
# How long the jobs get to finish after the engine is back, as a multiple of the bound.
FINISH_FACTOR = 8
# How long recovery may take past its bound before the wait gives up: a slower recovery is
# recorded as over the bound, a wait this long means it did not happen.
LATE_FACTOR = 2
# Prometheus scrapes Temporal's counter on an interval, so the count trails the timeouts by about
# two of them.
COUNT_LAG_S = 90.0


@dataclass(frozen=True)
class Engine:
    name: str
    kind: Literal["deployment", "statefulset"]
    namespace: str
    workload: str
    # Whether the heartbeats of the pool workers need the engine: Temporal records them and keeps
    # them in its own database, and the app database is not on that path.
    heartbeats: bool


ENGINES = {
    "temporal": Engine("temporal", "deployment", "dsy-infra", "temporal-frontend", True),
    "appdb": Engine("appdb", "statefulset", "dsy-infra", "appdb", False),
    "tempdb": Engine("tempdb", "statefulset", "dsy-infra", "temporaldb", True),
}
_ID = re.compile(r"^engine_(?P<engine>temporal|appdb|tempdb)_(?P<length>short|long)$")


def parse(scenario_id: str) -> tuple[Engine, Literal["short", "long"]]:
    found = _ID.match(scenario_id)
    if found is None:
        raise ValueError(f"{scenario_id} is not an engine outage id")
    return ENGINES[found["engine"]], found["length"]


def outage_s(entry: Entry, length: str) -> float:
    """The outage length: the entry's heartbeat timeout times the fraction of `length`."""
    return resolve(entry)["heartbeat_s"].value * FRACTION[length]


def reruns(engine: Engine, length: str) -> bool:
    """Whether the outage times out the in-flight attempts, so each runs again as a new attempt:
    only an engine the heartbeats need, down for longer than the heartbeat timeout, does."""
    return length == "long" and engine.heartbeats


class Platform(Protocol):
    def submit(self, count: int) -> list[str]:
        """Accepts `count` jobs whose simulate task outlasts the outage, and returns their ids."""

    def simulating(self, job_ids: list[str]) -> list[str]:
        """The jobs whose simulate task is running now."""

    def engine(self, engine: Engine, replicas: int) -> None: ...

    def engine_ready(self, engine: Engine) -> Observation:
        """Whether the engine's pod is ready and both API ports answer `/readyz`."""

    def rerunning(self, job_ids: list[str]) -> list[str]:
        """The jobs whose simulate task has started a second attempt."""

    def finished(self, job_ids: list[str]) -> Observation:
        """Whether every job is in a terminal state."""

    def read(self, job_ids: list[str]) -> list["JobEvidence"]: ...

    def heartbeat_timeouts(self) -> float:
        """The heartbeat timeouts Temporal counted since the run began."""


@dataclass
class JobEvidence:
    job_id: str
    status: str
    # The attempt numbers of the simulate task's `task.started` events.
    started: list[int]
    succeeded_events: int
    executions: int
    # The producer attempt and the uri of the simulate task's result in the status, if any.
    result_attempt: str | None
    result_uri: str | None
    # The times those `task.started` events carry, in the same order: the moment the worker began
    # each attempt, not the moment the event was written.
    started_at: list[datetime] = field(default_factory=list)


@dataclass
class Outage:
    jobs: list[str]
    in_flight: list[str]
    outage_s: float
    recovery_s: float
    storm_fired: bool
    heartbeat_timeouts: float
    evidence: list[JobEvidence] = field(default_factory=list)
    # What the wait for the new attempts last read when it ran out.
    missed: str | None = None
    # Seconds from the engine going down until it and both API ports answered.
    ready_s: float = 0.0
    # Seconds from the engine going down until the run saw every new attempt, which is when the
    # attempt ended and its `task.started` event was written; None when no new attempt was awaited.
    seen_s: float | None = None

    @property
    def reran(self) -> list[str]:
        return [e.job_id for e in self.evidence if len(set(e.started)) > 1]


def invariants(entry: Entry, run: Outage) -> dict[str, bool]:
    held = {
        "no_job_lost": all(e.status == "succeeded" for e in run.evidence),
        "no_job_doubled": all(e.executions == 1 and e.succeeded_events == 1 for e in run.evidence),
        "outputs_per_attempt": all(_scoped(e) for e in run.evidence),
        "every_admitted_task_ran": all(e.started for e in run.evidence),
    }
    return {name: held[name] for name in entry.invariants}


def _scoped(evidence: JobEvidence) -> bool:
    """The result of the task sits under the attempt that finished it, and no attempt number
    repeats."""
    if not evidence.started or evidence.result_uri is None:
        return False
    final = attempt_identity(max(evidence.started), 0)
    return (
        evidence.result_attempt == final
        and f"/{final}/" in evidence.result_uri
        and len(set(evidence.started)) == len(evidence.started)
    )


def observed(engine: Engine, length: str, run: Outage) -> tuple[list[str], bool]:
    """What the run saw, in sentences, and whether it is what an outage of `engine` for `length`
    expects of the platform."""
    reran, held = run.reran, len(run.in_flight)
    lines = [
        f"outage of {run.outage_s:g} s, {len(run.jobs)} jobs, {held} with a running simulate task "
        f"when the engine went down",
        f"{len(reran)} of {held} in-flight simulate tasks ran again as a new attempt "
        f"({sorted(e.started[-1] for e in run.evidence if e.job_id in reran)})",
        f"heartbeat timeouts counted by Temporal: {run.heartbeat_timeouts:g}",
        f"{STORM} fired: {'yes' if run.storm_fired else 'no'}",
        f"engine and API ready again {run.ready_s:.0f} s after the outage began",
        f"recovery took {run.recovery_s:.0f} s",
    ]
    if run.seen_s is not None:
        lines.append(
            f"the new attempts were seen {run.seen_s:.0f} s after the outage began, when they ended"
        )
    expect_rerun = reruns(engine, length)
    as_expected = bool(reran) and set(reran) <= set(run.in_flight) if expect_rerun else not reran
    if not as_expected:
        lines.append(
            "expected a new attempt for the in-flight tasks after the long outage"
            if expect_rerun
            else f"expected nothing to re-run after the {length} outage"
        )
    return lines, as_expected


def run_outage(
    entry: Entry,
    platform: Platform,
    cluster: Cluster,
    engine: Engine,
    length: str,
    jobs: int,
    clock: Callable[[], float] = time.monotonic,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Outage:
    """Holds jobs at their simulate task, takes the engine down for the length and waits for the
    jobs to end.

    The recovery is read from the moment the engine goes down until it is ready and, when the
    outage times the in-flight tasks out, every one has started its new attempt: the bound of the
    entry covers both. The workflow writes an attempt's `task.started` event only once the attempt
    ends, so the run sees a new attempt a whole simulate run after it began, and reads its start
    from the time the event carries instead.
    """
    value_s, _ = bound_s(entry)
    length_s = outage_s(entry, length)
    ids = platform.submit(jobs)
    cluster.wait_for(
        State("a simulate task is running", lambda: _found(platform.simulating(ids), "running")),
        value_s,
    )
    flying = platform.simulating(ids)
    timeouts_before = platform.heartbeat_timeouts()
    cluster.annotate(f"{entry.id}: {engine.name} down for {length_s:g} s")
    platform.engine(engine, 0)
    down = clock()
    down_at = now()
    cluster.wait_for(
        State("the outage has lasted its length", lambda: _lasted(clock, down, length_s)),
        length_s + 5,
    )
    platform.engine(engine, 1)
    cluster.annotate(f"{entry.id}: {engine.name} back")
    cluster.wait_for(
        State(f"{engine.name} is ready", lambda: platform.engine_ready(engine)),
        value_s * LATE_FACTOR,
    )
    ready_s = clock() - down
    missed = None
    if reruns(engine, length):
        # The deadline also covers the new attempt's whole run, because the attempt is seen only
        # once it ends.
        try:
            cluster.wait_for(
                State(
                    "every in-flight task started a new attempt",
                    lambda: _all_started_again(platform, flying),
                ),
                value_s * LATE_FACTOR,
            )
        except DeadlineExceeded as late:
            missed = f"{late.state} was not observed within {late.deadline_s:g} s: {late.last}"
    recovery = clock() - down
    seen_s = None
    storm = _storm(cluster)
    cluster.wait_for(
        State("every job ended", lambda: platform.finished(ids)), value_s * FINISH_FACTOR + length_s
    )
    evidence = platform.read(ids)
    if reruns(engine, length) and missed is None:
        restarted = _restarted_s(evidence, flying, down_at)
        if restarted is not None:
            seen_s, recovery = recovery, max(ready_s, restarted)
    reran = sum(1 for e in evidence if len(set(e.started)) > 1)
    try:
        cluster.wait_for(
            State(
                "Temporal's heartbeat timeout count covers the re-runs",
                lambda: _counted(platform, timeouts_before, reran),
            ),
            COUNT_LAG_S,
        )
    except DeadlineExceeded:
        # The record states the count as read: a count below the re-runs is itself an observation.
        pass
    return Outage(
        jobs=ids,
        in_flight=flying,
        outage_s=length_s,
        recovery_s=recovery,
        storm_fired=storm or _storm(cluster),
        heartbeat_timeouts=platform.heartbeat_timeouts() - timeouts_before,
        missed=missed,
        ready_s=ready_s,
        seen_s=seen_s,
        evidence=evidence,
    )


def _restarted_s(evidence: list[JobEvidence], flying: list[str], down_at: datetime) -> float | None:
    """Seconds from `down_at` until the last in-flight job began its first attempt after it, or
    None when one of them shows no such start."""
    firsts = []
    for e in evidence:
        if e.job_id in flying:
            after = [at for at in e.started_at if at > down_at]
            if not after:
                return None
            firsts.append(min(after))
    return (max(firsts) - down_at).total_seconds() if firsts else None


def _storm(cluster: Cluster) -> bool:
    return STORM in {a.name for a in cluster.alerts()}


def _all_started_again(platform: Platform, flying: list[str]) -> Observation:
    again = set(platform.rerunning(flying))
    return Observation(set(flying) <= again, f"{len(again & set(flying))} of {len(flying)} again")


def _counted(platform: Platform, before: float, reran: int) -> Observation:
    moved = platform.heartbeat_timeouts() - before
    return Observation(moved >= reran, f"{moved:g} timeouts counted for {reran} re-runs")


def _found(found: list[str], what: str) -> Observation:
    return Observation(bool(found), f"{len(found)} {what}")


def _lasted(clock: Callable[[], float], start: float, length_s: float) -> Observation:
    elapsed = clock() - start
    return Observation(elapsed >= length_s, f"down for {elapsed:.0f} of {length_s:g} s")
