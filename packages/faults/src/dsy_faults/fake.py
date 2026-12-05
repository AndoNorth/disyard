"""An in-memory cluster that follows the `Cluster` interface.

Time is a count of steps: each unsatisfied read in `wait_for` advances every pending replacement by
one step, so a test needs no sleep, and a pod with `start_steps` steps to start is seen Pending for
that many unsatisfied reads.
"""

import itertools
from dataclasses import dataclass, replace

from .cluster import Alert, Observation, Pod, State
from .errors import DeadlineExceeded, NotFound


@dataclass
class Call:
    method: str
    args: tuple


@dataclass
class _Deployment:
    namespace: str
    replicas: int
    labels: dict[str, str]
    generation: int = 1


class FakeCluster:
    def __init__(
        self,
        deployments: dict[str, tuple[str, int, dict[str, str]]] | None = None,
        nodes: tuple[str, ...] = ("node-1", "node-2"),
        start_steps: int = 2,
        step_s: float = 5.0,
    ):
        self.calls: list[Call] = []
        self.annotations: list[str] = []
        self.firing: list[Alert] = []
        self.step_s = step_s
        self.start_steps = start_steps
        self._uids = itertools.count(1)
        self._nodes = {node: True for node in nodes}
        self._deployments = {
            name: _Deployment(namespace, replicas, labels)
            for name, (namespace, replicas, labels) in (deployments or {}).items()
        }
        self._pods: dict[str, Pod] = {}
        self._owner: dict[str, str] = {}
        self._starting: list[list] = []
        for name, deployment in self._deployments.items():
            for _ in range(deployment.replicas):
                self._add(name, ready_in=0)
        self._settle()

    def _record(self, method: str, *args) -> None:
        self.calls.append(Call(method, args))

    def _ready_nodes(self) -> list[str]:
        return [node for node, up in self._nodes.items() if up]

    def _add(self, deployment: str, ready_in: int) -> None:
        spec = self._deployments[deployment]
        number = next(self._uids)
        pod = Pod(
            name=f"{deployment}-{number}",
            namespace=spec.namespace,
            uid=f"uid-{number}",
            node=None,
            phase="Pending",
            labels=dict(spec.labels),
        )
        self._pods[pod.name] = pod
        self._owner[pod.name] = deployment
        self._starting.append([pod.name, ready_in])

    def _settle(self) -> None:
        """Binds Pending pods whose start steps ran out to a ready node, the one with the fewest
        pods."""
        for entry in list(self._starting):
            name, remaining = entry
            if remaining > 0:
                entry[1] -= 1
                if entry[1] > 0:
                    continue
            ready = self._ready_nodes()
            if not ready:
                continue
            load = {node: 0 for node in ready}
            for pod in self._pods.values():
                if pod.node in load:
                    load[pod.node] += 1
            node = min(ready, key=lambda n: (load[n], n))
            self._pods[name] = replace(self._pods[name], node=node, phase="Running")
            self._starting.remove(entry)

    def _reconcile(self) -> None:
        for name, spec in self._deployments.items():
            owned = self._owned(name)
            for _ in range(spec.replicas - len(owned)):
                self._add(name, ready_in=self.start_steps)
            for extra in owned[spec.replicas :]:
                self._drop(extra.name)

    def _owned(self, deployment: str) -> list[Pod]:
        return [p for p in self._pods.values() if self._owner[p.name] == deployment]

    def _drop(self, pod: str) -> None:
        self._pods.pop(pod, None)
        self._owner.pop(pod, None)
        self._starting = [entry for entry in self._starting if entry[0] != pod]

    def pods(self) -> list[Pod]:
        return sorted(self._pods.values(), key=lambda p: p.name)

    def delete_pod(self, selector: str, grace: int | None) -> list[Pod]:
        self._record("delete_pod", selector, grace)
        wanted = dict(pair.split("=", 1) for pair in selector.split(",") if pair)
        hit = [p for p in self.pods() if all(p.labels.get(k) == v for k, v in wanted.items())]
        if not wanted or not hit:
            raise NotFound("pod", selector)
        for pod in hit:
            self._drop(pod.name)
        self._reconcile()
        return hit

    def rollout_restart(self, deployment: str) -> int:
        self._record("rollout_restart", deployment)
        spec = self._deployments.get(deployment)
        if spec is None:
            raise NotFound("deployment", deployment)
        spec.generation += 1
        for pod in self._owned(deployment):
            self._drop(pod.name)
        self._reconcile()
        return spec.generation

    def scale(self, deployment: str, replicas: int) -> None:
        self._record("scale", deployment, replicas)
        spec = self._deployments.get(deployment)
        if spec is None:
            raise NotFound("deployment", deployment)
        spec.replicas = replicas
        self._reconcile()

    def node_stop(self, node: str) -> None:
        self._record("node_stop", node)
        if node not in self._nodes:
            raise NotFound("node", node)
        self._nodes[node] = False
        for pod in [p for p in self._pods.values() if p.node == node]:
            self._drop(pod.name)
        self._reconcile()

    def node_start(self, node: str) -> None:
        self._record("node_start", node)
        if node not in self._nodes:
            raise NotFound("node", node)
        self._nodes[node] = True
        self._settle()

    def wait_for(self, state: State, deadline_s: float) -> Observation:
        self._record("wait_for", state.name, deadline_s)
        elapsed = 0.0
        while True:
            observation = state.probe()
            if observation.satisfied:
                return observation
            if elapsed + self.step_s > deadline_s:
                raise DeadlineExceeded(state.name, deadline_s, observation.detail)
            elapsed += self.step_s
            self._settle()

    def alerts(self) -> list[Alert]:
        self._record("alerts")
        return list(self.firing)

    def annotate(self, text: str) -> None:
        self._record("annotate", text)
        self.annotations.append(text)
