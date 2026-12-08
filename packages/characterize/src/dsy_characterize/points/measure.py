"""The pure arithmetic of the throughput and latency points: completions per second of a step,
the saturation point, and the percentiles of a Prometheus histogram.

Nothing here reads a cluster, so each function is tested from recorded readings.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..model import Measurement
from ..report.collect import describe

# Completions are counted in buckets of this many seconds.
BUCKET_S = 10.0
# The saturation point is the first rate at which completions per second rise by less than this.
RISE = 1.05


@dataclass(frozen=True)
class StepRate:
    rate_per_s: float
    achieved_per_s: float


def completion_rates(terminal_at: Sequence[float], bucket_s: float = BUCKET_S) -> list[float]:
    """Completions per second in each whole bucket from the first to the last completion.

    The bucket that holds the last completion is dropped when more than one bucket exists, since
    it covers the time after the run ended, which a rate reads as a fall."""
    if not terminal_at:
        return []
    first = min(terminal_at)
    last = max(terminal_at)
    buckets = int((last - first) // bucket_s) + 1
    counts = [0] * buckets
    for t in terminal_at:
        counts[int((t - first) // bucket_s)] += 1
    if buckets > 1:
        counts.pop()
    return [c / bucket_s for c in counts]


def achieved_rate(accepted_at: float, terminal_at: Sequence[float]) -> float:
    """Jobs ended per second between the acceptance of the first job and the last completion."""
    if not terminal_at:
        return 0.0
    span = max(terminal_at) - accepted_at
    return len(terminal_at) / span if span > 0 else 0.0


def saturation(steps: Sequence[StepRate]) -> StepRate | None:
    """The first step, in the order of the rates, whose achieved rate is not at least `RISE` times
    that of the step before it; none when every step still rose."""
    ordered = sorted(steps, key=lambda s: s.rate_per_s)
    for before, step in zip(ordered, ordered[1:], strict=False):
        if step.achieved_per_s < before.achieved_per_s * RISE:
            return step
    return None


def quantile(buckets: Sequence[tuple[float, float]], q: float) -> float:
    """The `q` quantile (0 to 1) of cumulative `(le, count)` buckets, interpolated linearly inside
    the bucket that holds it as Prometheus's `histogram_quantile` does. A quantile in the `+Inf`
    bucket is the upper bound of the last finite one."""
    total = buckets[-1][1]
    if total <= 0:
        raise ValueError("the histogram has no observation")
    rank = q * total
    lower_le, lower_count = 0.0, 0.0
    for le, count in buckets:
        if count >= rank:
            if math.isinf(le):
                return lower_le
            if count == lower_count:
                return le
            return lower_le + (le - lower_le) * (rank - lower_count) / (count - lower_count)
        lower_le, lower_count = le, count
    return lower_le


def histogram_measurement(
    name: str,
    unit: str,
    buckets: Sequence[tuple[float, float]],
    total_sum: float,
    query: str,
) -> Measurement | None:
    """A measurement of the observations a histogram gained over a window, or none when it gained
    none. A histogram has no sample values, so `min` and `max` are the bounds of the lowest and
    highest bucket that gained an observation and `stdev` is 0, which the `query` says."""
    cumulative = sorted(buckets)
    n = cumulative[-1][1]
    if n <= 0:
        return None
    previous, first, last = 0.0, None, None
    lower = 0.0
    for le, count in cumulative:
        if count > previous:
            first = lower if first is None else first
            last = le
        previous, lower = count, le
    finite = [le for le, _ in cumulative if not math.isinf(le)]
    last = finite[-1] if last is None or math.isinf(last) else last
    p = [quantile(cumulative, q) for q in (0.5, 0.9, 0.99)]
    return Measurement(
        name=name,
        unit=unit,
        n=round(n),
        warmup_discarded=0,
        min=min(first or 0.0, p[0]),
        p50=p[0],
        p90=max(p[0], p[1]),
        p99=max(p[0], p[1], p[2]),
        max=max(last, p[2]),
        mean=total_sum / n,
        stdev=0.0,
        query=f"{query} (percentiles interpolated within buckets; max is a bucket bound, stdev 0)",
    )


def scalar(name: str, unit: str, value: float, query: str) -> Measurement:
    return describe(name, unit, [value], warmup_discarded=0, query=query)
