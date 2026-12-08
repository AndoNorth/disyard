"""The pod operations of the scenarios, as the commands a person would type."""

import json
import time

from dsy_clusterkit import kubectl as run_kubectl
from dsy_faults.docker import require_lock

CONTEXT = "kind-dsy"


def delete_argv(namespace: str, pod: str, grace: int | None) -> list[str]:
    """The arguments of a pod delete: the pod's own grace period for `None`, else that many
    seconds, and a zero is forced so the kubelet does not wait for the container."""
    flags = [] if grace is None else [f"--grace-period={grace}"]
    if grace == 0:
        flags.append("--force")
    return ["--namespace", namespace, "delete", "pod", pod, "--wait=false", *flags]


def delete_pod(namespace: str, pod: str, grace: int | None, context: str = CONTEXT) -> None:
    require_lock()
    run_kubectl(context, *delete_argv(namespace, pod, grace))


def ready_pods(namespace: str, selector: str, context: str = CONTEXT) -> list[str]:
    """The names of the pods of `selector` that are ready and not being deleted."""
    out = run_kubectl(
        context, "--namespace", namespace, "get", "pods", "-l", selector, "-o", "json"
    )
    return sorted(item["metadata"]["name"] for item in json.loads(out)["items"] if _ready(item))


def _ready(item: dict) -> bool:
    if item["metadata"].get("deletionTimestamp"):
        return False
    conditions = item.get("status", {}).get("conditions", [])
    return any(c["type"] == "Ready" and c["status"] == "True" for c in conditions)


def wait_replacement(
    namespace: str, selector: str, old: str, timeout_s: float, context: str = CONTEXT
) -> str:
    """The name of the ready pod of `selector` that is not `old`, polled until the deadline."""
    deadline = time.monotonic() + timeout_s
    while True:
        fresh = [name for name in ready_pods(namespace, selector, context) if name != old]
        if fresh:
            return fresh[0]
        if time.monotonic() > deadline:
            raise TimeoutError(f"no ready replacement of pod {old} within {timeout_s:.0f} s")
        time.sleep(1.0)
