"""The soak's injectors for the disruptions a `Cluster` cannot run alone: each does the fault of its
catalogue entry and waits only for the platform to be whole again, within the entry's bound.

The catalogue's own scenarios also submit jobs of their own and judge them, which under the soak's
load queue for longer than any bound, so the soak judges recovery from its own load instead.
"""

import json
import time

from dsy_acceptance.e2e import CONTEXT
from dsy_acceptance.failures.engines.outage import ENGINES, outage_s, parse
from dsy_acceptance.failures.intake import wiring
from dsy_broker.suite import ACCEPTED, golden
from dsy_broker.suite import poison as vectors
from dsy_clusterkit import CONTROL, INFRA, WORKERS, kubectl
from dsy_faults.bounds import bound_s, resolve
from dsy_faults.cluster import Cluster, Observation, State
from dsy_faults.errors import FaultsError
from dsy_faults.scenario import Entry

from .timetable import Injector

# The deadline for a disruption to be undone is this many times its bound, as the catalogue's own
# scenarios allow a late recovery.
LATE_FACTOR = 2
# A started node container needs its kubelet to post ready status again.
NODE_RESTART_S = 300.0
PLACEMENT = "app.kubernetes.io/name=placement"
SIMULATE = "app.kubernetes.io/name=simulate-worker"
BROKER = "app=rabbitmq"
MIRROR = ("deployment", INFRA, "mirror")
# The vector each poison entry publishes on the intake queue.
POISON_VECTORS = {
    "poison_message": "not-json",
    "poison_previous_major": "wrong-major",
    "poison_schema_invalid": "schema-invalid-data",
}


def _items(namespace: str, resource: str, *args: str) -> list[dict]:
    out = kubectl(CONTEXT, f"--namespace={namespace}", "get", resource, *args, "-o", "json")
    return json.loads(out)["items"]


def _ready(item: dict) -> bool:
    return "deletionTimestamp" not in item["metadata"] and any(
        c["type"] == "Ready" and c["status"] == "True"
        for c in item.get("status", {}).get("conditions", [])
    )


def _workload_ready(kind: str, namespace: str, name: str) -> State:
    def probe() -> Observation:
        out = kubectl(CONTEXT, f"--namespace={namespace}", "get", f"{kind}/{name}", "-o", "json")
        ready = json.loads(out)["status"].get("readyReplicas", 0)
        return Observation(ready >= 1, f"{kind}/{name} has {ready} ready replicas")

    return State(f"{kind}/{name} is ready", probe)


def _replaced(namespace: str, selector: str, gone: set[str]) -> State:
    def probe() -> Observation:
        found = _items(namespace, "pods", "-l", selector)
        ok = bool(found) and all(_ready(p) and p["metadata"]["uid"] not in gone for p in found)
        return Observation(ok, f"{len(found)} pods of {selector}, replacements Ready: {ok}")

    return State(f"the pods of {selector} are replaced and Ready", probe)


def _scaled(kind: str, namespace: str, name: str, replicas: int) -> None:
    kubectl(
        CONTEXT, f"--namespace={namespace}", "scale", f"{kind}/{name}", f"--replicas={replicas}"
    )


def _deadline(entry: Entry) -> float:
    return bound_s(entry)[0] * LATE_FACTOR


def engine_outage(cluster: Cluster, entry: Entry, seed: int) -> None:
    """Takes the engine down for the entry's outage length and back, and waits until it is ready."""
    engine, length = parse(entry.id)
    _scaled(engine.kind, engine.namespace, engine.workload, 0)
    try:
        time.sleep(outage_s(entry, length))
    finally:
        _scaled(engine.kind, engine.namespace, engine.workload, 1)
    cluster.wait_for(
        _workload_ready(engine.kind, engine.namespace, engine.workload), _deadline(entry)
    )


def pod_restart(namespace: str, selector: str) -> Injector:
    """Force deletes the pods of the selector and waits for Ready replacements."""

    def inject(cluster: Cluster, entry: Entry, seed: int) -> None:
        gone = {p.uid for p in cluster.delete_pod(selector, 0)}
        cluster.wait_for(_replaced(namespace, selector, gone), _deadline(entry))

    return inject


def pool_rollout(cluster: Cluster, entry: Entry, seed: int) -> None:
    """Restarts the simulate pool's deployment while tasks run, and waits for the rollout."""
    cluster.rollout_restart(f"{WORKERS}/simulate-worker")
    kubectl(
        CONTEXT,
        f"--namespace={WORKERS}",
        "rollout",
        "status",
        "deployment/simulate-worker",
        f"--timeout={int(_deadline(entry))}s",
    )


def workflow_rollout(cluster: Cluster, entry: Entry, seed: int) -> None:
    """Restarts the workflow worker deployment, whose name carries the build it runs."""
    names = [d["metadata"]["name"] for d in _items(CONTROL, "deployments")]
    (name,) = [n for n in names if n.startswith("workflow-worker")]
    cluster.rollout_restart(f"{CONTROL}/{name}")
    kubectl(
        CONTEXT,
        f"--namespace={CONTROL}",
        "rollout",
        "status",
        f"deployment/{name}",
        f"--timeout={int(_deadline(entry))}s",
    )


def node_loss(cluster: Cluster, entry: Entry, seed: int) -> None:
    """Stops the node of a simulate worker pod for the heartbeat timeout and the node grace of the
    entry's bound, starts it again and waits until the simulate pods are Ready on Ready nodes."""
    pods = cluster.pods(SIMULATE)
    nodes = sorted({p.node for p in pods if p.node})
    if len(nodes) < 2:
        raise FaultsError(f"simulate pods run on {len(nodes)} nodes, so a lost node has no peer")
    lost = nodes[seed % len(nodes)]
    wanted = len(pods)
    inputs = resolve(entry)
    cluster.node_stop(lost)
    try:
        time.sleep(inputs["heartbeat_s"].value + inputs["node_grace_s"].value)
    finally:
        cluster.node_start(lost)

    def probe() -> Observation:
        listed = _items(WORKERS, "pods", "-l", SIMULATE)
        ready = sum(1 for p in listed if _ready(p))
        nodes_ready = all(_ready(n) for n in _node_items())
        return Observation(
            ready >= wanted and nodes_ready, f"{ready} of {wanted} simulate pods Ready"
        )

    cluster.wait_for(State("the simulate pods are Ready again", probe), NODE_RESTART_S)


def _node_items() -> list[dict]:
    out = kubectl(CONTEXT, "get", "nodes", "-l", "dsy.dev/pool=simulate", "-o", "json")
    return json.loads(out)["items"]


def mirror_down(cluster: Cluster, entry: Entry, seed: int) -> None:
    """Takes the package mirror down for two backoffs and back."""
    kind, namespace, name = MIRROR
    _scaled(kind, namespace, name, 0)
    try:
        time.sleep(resolve(entry)["backoff_s"].value * 2)
    finally:
        _scaled(kind, namespace, name, 1)
    cluster.wait_for(_workload_ready(kind, namespace, name), _deadline(entry))


def poison(cluster: Cluster, entry: Entry, seed: int) -> None:
    """Publishes the entry's poison event on the intake queue, which admission dead-letters."""
    body = vectors()[POISON_VECTORS[entry.id]][0]
    queue = wiring.intake_queue(json.loads(golden()[ACCEPTED])["priorityclass"])
    with wiring.publisher() as publish:
        if not publish(queue, body):
            raise FaultsError(f"the intake queue did not accept the {entry.id} event")


def injectors() -> dict[str, Injector]:
    """An injector for each disruption the timetable plans other than the hard crash."""
    found: dict[str, Injector] = {
        "scheduler_restart": pod_restart(CONTROL, PLACEMENT),
        "broker_restart": pod_restart(INFRA, BROKER),
        "node_loss": node_loss,
        "rollout_pool_worker": pool_rollout,
        "rollout_workflow_worker": workflow_rollout,
        "compile_mirror_down": mirror_down,
    }
    for engine in ENGINES:
        found[f"engine_{engine}_long"] = engine_outage
    for scenario in POISON_VECTORS:
        found[scenario] = poison
    return found
