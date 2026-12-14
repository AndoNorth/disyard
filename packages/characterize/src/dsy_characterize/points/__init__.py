"""The throughput and latency points, registered under their names.

The modules behind them are imported when a point runs, not here: this package is imported with
`dsy_characterize` itself, which Temporal's workflow sandbox imports for the harness's job, and the
sandbox refuses the filesystem calls these modules make at import."""

from contextlib import contextmanager
from typing import Any

from ..model import Measurement
from ..registry import Context, register

OWNER = 1045


@contextmanager
def cluster_live(ctx: Context):
    """The live cluster as the lock holder sees it: Deployments through `Cluster.scale`, the load
    through `dsy-load` and the readings from a port-forward to Prometheus."""
    from dsy_faults.alerts import forwarded
    from dsy_faults.kube import KubeCluster
    from dsy_obs.query import prom

    from ..report.collect import live_fetch
    from ..report.runner import dispatch_endpoint
    from .live import (
        CONTEXT,
        Live,
        dsy_load_step,
        read_deployment_facts,
        read_node_facts,
        read_pods,
    )

    cluster = KubeCluster()
    with forwarded(CONTEXT, "dsy-obs", "svc/prometheus", 9090) as address:
        live = Live(
            scale=cluster.scale,
            pods=read_pods,
            deployment_facts=read_deployment_facts,
            node_facts=read_node_facts,
            run_step=dsy_load_step(ctx.data_dir, dispatch_endpoint()),
            instant=lambda expr: prom(address, expr),
        )
        yield live, live_fetch(address)


def run_throughput(ctx: Context) -> Any:
    from .sweeps import sweep_throughput

    with cluster_live(ctx) as (live, fetch):
        return sweep_throughput(ctx, live, fetch)


def run_latency(ctx: Context) -> Any:
    from .sweeps import sweep_latency

    with cluster_live(ctx) as (live, fetch):
        return sweep_latency(ctx, live, fetch)


def measure_throughput(raw: Any) -> list[Measurement]:
    from .sweeps import measure_throughput as measure

    return measure(raw)


def measure_latency(raw: Any) -> list[Measurement]:
    from .sweeps import measure_latency as measure

    return measure(raw)


def run_compile(ctx: Context) -> Any:
    from .compile import sweep_compile

    with cluster_live(ctx) as (live, fetch):
        return sweep_compile(ctx, live, fetch)


def measure_compile(raw: Any) -> list[Measurement]:
    from .compile import measure_compile as measure

    return measure(raw)


def run_aggregate(ctx: Context) -> Any:
    from .aggregate import sweep_aggregate

    with cluster_live(ctx) as (live, fetch):
        return sweep_aggregate(ctx, live, fetch)


def measure_aggregate(raw: Any) -> list[Measurement]:
    from .aggregate import measure_aggregate as measure

    return measure(raw)


def run_caps(ctx: Context) -> Any:
    from .caps import sweep_caps

    with cluster_live(ctx) as (live, fetch):
        return sweep_caps(ctx, live, fetch)


def measure_caps(raw: Any) -> list[Measurement]:
    from .caps import measure_caps as measure

    return measure(raw)


def run_controlplane(ctx: Context) -> Any:
    from .controlplane import sweep_controlplane

    with cluster_live(ctx) as (live, fetch):
        return sweep_controlplane(ctx, live, fetch)


def measure_controlplane(raw: Any) -> list[Measurement]:
    from .controlplane import measure_controlplane as measure

    return measure(raw)


def run_footprint(ctx: Context) -> Any:
    from .footprint import sweep_footprint

    with cluster_live(ctx) as (live, fetch):
        return sweep_footprint(ctx, live, fetch)


def measure_footprint(raw: Any) -> list[Measurement]:
    from .footprint import measure_footprint as measure

    return measure(raw)


register("throughput", owner=OWNER, run=run_throughput, measure=measure_throughput)
register("latency", owner=OWNER, run=run_latency, measure=measure_latency)
register("compile", owner=1046, run=run_compile, measure=measure_compile)
register("aggregate", owner=1046, run=run_aggregate, measure=measure_aggregate)
register("caps", owner=1047, run=run_caps, measure=measure_caps)
register("controlplane", owner=1047, run=run_controlplane, measure=measure_controlplane)
register("footprint", owner=1048, run=run_footprint, measure=measure_footprint)
