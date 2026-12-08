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


register("throughput", owner=OWNER, run=run_throughput, measure=measure_throughput)
register("latency", owner=OWNER, run=run_latency, measure=measure_latency)
