"""The throughput and latency points, registered under their names."""

from collections.abc import Callable
from contextlib import contextmanager
from typing import Any

from dsy_faults.alerts import forwarded
from dsy_faults.kube import KubeCluster
from dsy_obs.query import prom

from ..registry import Context, register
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
from .sweeps import measure_latency, measure_throughput, sweep_latency, sweep_throughput

OWNER = 1045


@contextmanager
def cluster_live(ctx: Context):
    """The live cluster as the lock holder sees it: Deployments through `Cluster.scale`, the load
    through `dsy-load` and the readings from a port-forward to Prometheus."""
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


def _driver(sweep: Callable[..., dict]) -> Callable[[Context], Any]:
    def run(ctx: Context) -> Any:
        with cluster_live(ctx) as (live, fetch):
            return sweep(ctx, live, fetch)

    return run


register("throughput", owner=OWNER, run=_driver(sweep_throughput), measure=measure_throughput)
register("latency", owner=OWNER, run=_driver(sweep_latency), measure=measure_latency)
