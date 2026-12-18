"""The pod operations of the scenarios, through the failure library's cluster."""

from dsy_faults.cluster import Cluster, Observation, Pod, State
from dsy_faults.errors import FaultsError
from dsy_faults.kube import KubeCluster

from ..failures.execution.surfaces import SIMULATE

# How often a replacement is looked for. The scenarios wait on an observed pod, never a duration.
POLL_S = 1.0


def _named(cluster: Cluster, namespace: str, pod: str) -> Pod:
    """The simulate pod `pod`, refused when the selector would also match another pod, because the
    library deletes every pod a selector matches."""
    matches = [p for p in cluster.pods(SIMULATE) if p.namespace == namespace]
    if [p.name for p in matches] != [pod]:
        raise FaultsError(
            f"refusing to delete {pod}: the simulate pods in {namespace} are "
            f"{[p.name for p in matches]}"
        )
    return matches[0]


def delete_pod(
    namespace: str, pod: str, grace: int | None, cluster: KubeCluster | None = None
) -> None:
    """Deletes the simulate pod `pod`: after its own grace period for `None`, else after that many
    seconds, and a zero is forced so the kubelet does not wait for the container."""
    cluster = cluster or KubeCluster(poll_s=POLL_S)
    _named(cluster, namespace, pod)
    cluster.delete_pod(SIMULATE, grace)


def wait_replacement(
    namespace: str, selector: str, old: str, timeout_s: float, cluster: KubeCluster | None = None
) -> str:
    """The name of the running pod of `selector` that is not `old`, waited for to the deadline."""
    cluster = cluster or KubeCluster(poll_s=POLL_S)

    def probe() -> Observation:
        fresh = sorted(
            p.name
            for p in cluster.pods(selector)
            if p.namespace == namespace and p.name != old and p.phase == "Running"
        )
        return Observation(bool(fresh), fresh[0] if fresh else f"no running pod but {old}")

    return cluster.wait_for(State(f"a running replacement of pod {old}", probe), timeout_s).detail
