"""The rows of the node-size table that run on the Temporal-only harness.

Each row is a container size and a set of Temporal settings. The six required rows are spike S3b's
five configurations and a sixth with Postgres below 1 GiB; the two optional rows are the
questions spike S3b left open. Spike S3b's figures sit beside a row for the reader and are never
asserted against: another host and another run.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from unittest import mock

from ..harness import temporal
from ..harness.temporal import Limits

JOBS = 100_000
HISTORY_CACHE_KEY = "history.hostLevelCacheMaxSize"


@dataclass(frozen=True)
class SpikeS3b:
    """What spike S3b printed for a configuration (docs/delivery/spikes/temporal.md)."""

    outcome: str
    stalled_at_jobs: int | None
    jobs_per_s: float | None


@dataclass(frozen=True)
class RowSpec:
    id: str
    variant: str
    limits: Limits
    # The dynamic-config keys of the chart that the row keeps; None keeps what `limits` selects.
    keys: tuple[str, ...] | None
    optional: bool = False
    spike: SpikeS3b | None = None

    @property
    def point(self) -> str:
        return f"nodesize-{self.id}"


ROWS: tuple[RowSpec, ...] = (
    RowSpec(
        "default-2g",
        "temporal 2 GiB, default cache keys",
        Limits(temporal_mib=2048, capped_caches=False),
        None,
        spike=SpikeS3b("wedged at 24,125 jobs", 24_125, None),
    ),
    RowSpec(
        "default-3g",
        "temporal 3 GiB, default cache keys",
        Limits(temporal_mib=3072, capped_caches=False),
        None,
        spike=SpikeS3b("wedged at 39,412 jobs", 39_412, None),
    ),
    RowSpec(
        "history-cap-2g",
        "temporal 2 GiB, history cache cap only",
        Limits(temporal_mib=2048),
        (HISTORY_CACHE_KEY,),
        spike=SpikeS3b("wedged at 70,957 jobs", 70_957, None),
    ),
    RowSpec(
        "capped-2g",
        "temporal 2 GiB, both cache keys capped",
        Limits(temporal_mib=2048),
        None,
        spike=SpikeS3b("100,000 of 100,000 jobs", None, 32.4),
    ),
    RowSpec(
        "capped-1g",
        "temporal 1 GiB, both cache keys capped",
        Limits(temporal_mib=1024),
        None,
        spike=SpikeS3b("99,998 of 100,000 jobs, 2 failed", None, 34.1),
    ),
    RowSpec(
        "capped-1g-pg-512m",
        "temporal 1 GiB, both cache keys capped, postgres 512 MiB",
        Limits(temporal_mib=1024, postgres_mib=512),
        None,
    ),
    RowSpec(
        "capped-2g-2cpu",
        "temporal 2 GiB and 2 CPU, both cache keys capped",
        Limits(temporal_mib=2048, temporal_cpus=2.0),
        None,
        optional=True,
    ),
    RowSpec(
        "default-4g",
        "temporal 4 GiB, default cache keys",
        Limits(temporal_mib=4096, capped_caches=False),
        None,
        optional=True,
    ),
)


def by_id(row_id: str) -> RowSpec:
    try:
        return next(r for r in ROWS if r.id == row_id)
    except StopIteration:
        raise KeyError(f"unknown row {row_id!r}: {', '.join(r.id for r in ROWS)}") from None


def required() -> Iterator[RowSpec]:
    return (r for r in ROWS if not r.optional)


@contextmanager
def chart_keys(spec: RowSpec) -> Iterator[None]:
    """Runs a stack under the dynamic config of `spec`.

    The harness switches both cache keys together, and the history-only row needs one of them, so
    the chart settings it reads are narrowed here rather than the harness widened."""
    if spec.keys is None:
        yield
        return
    real = temporal.chart_settings

    def narrowed() -> dict:
        settings = real()
        kept = {k: v for k, v in settings["dynamic_config"].items() if k in spec.keys}
        return {**settings, "dynamic_config": kept}

    with mock.patch.object(temporal, "chart_settings", narrowed):
        yield
