"""The node loss scenario: one of the two simulate nodes of preset `soak` is stopped while
an attempt runs on it, and the platform must move the worker pod to the other node, run the task
again and accept one completion. The node is started again before the record is written.

A preset with fewer than two simulate nodes has no node for the pod to move to, so the scenario
records `not_reachable` there and touches nothing.
"""

import contextlib
import json
import time

from dsy_clusterkit import WORKERS
from dsy_faults.bounds import bound_s
from dsy_faults.cluster import Observation, State
from dsy_faults.errors import DeadlineExceeded

from .memory import deployment, kubectl
from .surfaces import SIMULATE, SIMULATE_DEPLOYMENT, Surfaces, live
from .worker import (
    HOLD_S,
    WAIT_FACTOR,
    Outcome,
    ended,
    entry_of,
    finish,
    old_pod,
    running,
    schedule_to_start_s,
    settle,
)

POOL_LABEL = "dsy.dev/pool=simulate"
# The kubelet default tolerates a not-ready node for 300 s before the pods on it are evicted. The
# catalogue's node grace covers only the 40 s the node controller takes to mark the node, so the
# wait adds the eviction toleration and a slow recovery is recorded as over, not as a timeout.
EVICTION_S = 300.0
# A started node container needs its kubelet to post ready status again.
RESTART_S = 300.0
JOB_END_S = 1800.0


def ready_nodes(surfaces: Surfaces) -> dict[str, bool]:
    """Each simulate node by name, true when its Ready condition is true."""
    listed = json.loads(kubectl(surfaces, "get", "nodes", "-l", POOL_LABEL, "-o", "json"))
    return {
        item["metadata"]["name"]: any(
            c["type"] == "Ready" and c["status"] == "True" for c in item["status"]["conditions"]
        )
        for item in listed["items"]
    }


def ready_pods(surfaces: Surfaces) -> dict[str, str | None]:
    """Each live simulate worker pod by name with its node, for the pods that are Running and Ready
    and not being deleted."""
    listed = json.loads(
        kubectl(surfaces, "get", "pods", f"--namespace={WORKERS}", "-l", SIMULATE, "-o", "json")
    )
    return {
        item["metadata"]["name"]: item["spec"].get("nodeName")
        for item in listed["items"]
        if "deletionTimestamp" not in item["metadata"]
        and any(
            c["type"] == "Ready" and c["status"] == "True"
            for c in item.get("status", {}).get("conditions", [])
        )
    }


def pod_ready_on(surfaces: Surfaces, node: str) -> State:
    def probe() -> Observation:
        found = ready_pods(surfaces)
        return Observation(node in found.values(), f"ready simulate pods and their nodes: {found}")

    return State(f"the simulate pod is Ready on node {node}", probe)


def settled(surfaces: Surfaces, nodes: list[str], pods: int) -> State:
    """Every listed node is Ready and exactly `pods` simulate pods are Ready."""

    def probe() -> Observation:
        seen = ready_nodes(surfaces)
        return Observation(
            all(seen.get(n) for n in nodes) and len(ready_pods(surfaces)) == pods,
            f"simulate nodes ready: {seen}; ready simulate pods: {list(ready_pods(surfaces))}",
        )

    return State(f"every simulate node is Ready and {pods} simulate pods are Ready", probe)


def node_loss() -> None:
    """Stops the node of a running simulate attempt, waits for the pod Ready on the other node and
    for a replacement attempt, starts the node again and reads that the job succeeded once."""
    began = time.monotonic()
    entry = entry_of("node_loss")
    value_s, _ = bound_s(entry)
    out = Outcome()
    with live() as surfaces:
        nodes = sorted(ready_nodes(surfaces))
        if len(nodes) < 2:
            out.reachable = False
            out.held = {name: True for name in entry.invariants}
            out.see(f"preset has {len(nodes)} simulate node, so a lost node has no pod to move to")
            finish(entry, out, began)
            return
        # A node holds one worker pod, so with two replicas the lost node's pod has no room on the
        # other node until the lost one returns. The scenario runs with one replica, the shape
        # where the pod can move, and puts the count back whatever happens.
        replicas = deployment(surfaces)["spec"]["replicas"]
        stopped: str | None = None
        try:
            if replicas != 1:
                surfaces.cluster.scale(SIMULATE_DEPLOYMENT, 1)
                surfaces.cluster.wait_for(settled(surfaces, nodes, 1), RESTART_S)
                out.see(f"simulate-worker scaled from {replicas} replicas to 1 for the run")
            job = surfaces.submit(HOLD_S)
            seen = surfaces.cluster.wait_for(running(surfaces, job), schedule_to_start_s())
            first_number, first_pod = surfaces.running_pod(job)
            pod = old_pod(surfaces, first_pod)
            lost = pod.node or ""
            other = next(n for n in nodes if n != lost)
            out.see(f"{seen.detail}, pod {pod.name} uid {pod.uid} on {lost}; nodes {nodes}")
            injected = time.monotonic()
            surfaces.cluster.node_stop(lost)
            stopped = lost
            out.see(f"stopped node {lost}")
            try:
                moved = surfaces.cluster.wait_for(
                    pod_ready_on(surfaces, other), WAIT_FACTOR * value_s + EVICTION_S
                )
                out.see(f"{moved.detail} after {time.monotonic() - injected:.1f} s")
                again = surfaces.cluster.wait_for(
                    running(surfaces, job, first_number), WAIT_FACTOR * value_s
                )
                out.recovery_s = time.monotonic() - injected
                out.see(f"replacement: {again.detail} after {out.recovery_s:.1f} s")
            except DeadlineExceeded as late:
                out.failed.append(f"the pod did not move and run the task again: {late}")
            # The job's aggregate task queues behind any work the pool still holds, which this
            # scenario does not bound, so the wait for the job's end is its own and generous.
            with contextlib.suppress(DeadlineExceeded):
                surfaces.cluster.wait_for(ended(surfaces, job), JOB_END_S)
            settle(surfaces, entry, job, out)
            first = next((a for a in surfaces.attempts(job) if a.number == first_number), None)
            out.expect(
                first is not None and first.ended != "completed",
                "the attempt on the lost node does not complete",
                f"first attempt {first.identity if first else first_number} ended "
                f"{first.ended if first else 'missing'}",
            )
        except DeadlineExceeded as late:
            out.failed.append(f"the scenario could not reach its injection point: {late}")
        finally:
            try:
                if stopped:
                    surfaces.cluster.node_start(stopped)
                    surfaces.cluster.wait_for(settled(surfaces, nodes, 1), RESTART_S)
                if replicas != 1:
                    surfaces.cluster.scale(SIMULATE_DEPLOYMENT, replicas)
                back = surfaces.cluster.wait_for(settled(surfaces, nodes, replicas), RESTART_S)
                out.see(f"cleanup: node {stopped} started, replicas {replicas}: {back.detail}")
            except DeadlineExceeded as late:
                out.failed.append(f"cleanup: the cluster was not put back: {late}")
    # `settle` also answers outputs_per_attempt, which this entry leaves to the scenarios that
    # exercise attempts.
    out.held = {name: ok for name, ok in out.held.items() if name in entry.invariants}
    finish(entry, out, began)
