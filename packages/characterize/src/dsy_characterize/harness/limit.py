"""The limit detector: the first limit a run reached, with its component and its signal.

A Temporal that is short of memory does not die. It wedges: throughput falls to zero, the
cgroup's `memory.events` `max` counter keeps rising and `OOMKilled` stays false (spike S3b), so a
detector that waits for an OOM kill waits for ever. This one reads a series of samples taken at
a fixed interval and returns the earliest of five signals, so a run can stop on a stall.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from ..model import Signal

# Healthy windows of the recorded runs never fell under 1,500 jobs a minute. The starved run
# crawled through 600 a minute about 1,600 s in, with `max` rising, before falling to zero; a
# window dipping to 870 a minute earlier in that run was noise, so 600 is the floor that catches
# the crawl and not the dip.
STALL_FLOOR_PER_MIN = 600.0
STALL_WINDOW_S = 60.0
DISK_FULL_PCT = 90
# `DsyHeartbeatTimeoutStorm` fires on more than 5 timeouts in 15 minutes.
TIMEOUT_STORM_COUNT = 5


@dataclass(frozen=True)
class Sample:
    t: float
    completed: int
    in_flight: int
    memory_max: int
    oom_killed: bool
    volumes_pct: Mapping[str, int] = field(default_factory=dict)
    timeouts_15m: int = 0


@dataclass(frozen=True)
class Limit:
    component: str
    signal: Signal
    t: float


def first_limit(component: str, samples: Sequence[Sample]) -> Limit | None:
    """The earliest limit of `samples`, or None for a healthy run. `component` names the container
    the memory, stall and timeout signals belong to; a full disk names its volume."""
    found = [
        limit
        for limit in (
            oom_killed(component, samples),
            disk_full(samples),
            timeout_storm(component, samples),
            stall(component, samples),
        )
        if limit
    ]
    return min(found, key=lambda limit: limit.t, default=None)


def oom_killed(component: str, samples: Sequence[Sample]) -> Limit | None:
    return next((Limit(component, "oom_killed", s.t) for s in samples if s.oom_killed), None)


def disk_full(samples: Sequence[Sample]) -> Limit | None:
    for s in samples:
        for volume, pct in s.volumes_pct.items():
            if pct > DISK_FULL_PCT:
                return Limit(volume, "disk_full", s.t)
    return None


def timeout_storm(component: str, samples: Sequence[Sample]) -> Limit | None:
    return next(
        (
            Limit(component, "timeout_storm", s.t)
            for s in samples
            if s.timeouts_15m > TIMEOUT_STORM_COUNT
        ),
        None,
    )


def stall(component: str, samples: Sequence[Sample]) -> Limit | None:
    """The first sample at which a window of at least `STALL_WINDOW_S` seconds, with work in
    flight, completed fewer than `STALL_FLOOR_PER_MIN` jobs a minute. It is a `memory_stall` when
    `max` rose over the window, and a `throughput_stall` when the harness reads no cause."""
    for i, now in enumerate(samples):
        start = next((s for s in reversed(samples[:i]) if now.t - s.t >= STALL_WINDOW_S), None)
        if start is None or start.completed == 0 or now.in_flight == 0:
            continue
        per_min = (now.completed - start.completed) / (now.t - start.t) * 60
        if per_min < STALL_FLOOR_PER_MIN:
            signal: Signal = (
                "memory_stall" if now.memory_max > start.memory_max else "throughput_stall"
            )
            return Limit(component, signal, now.t)
    return None
