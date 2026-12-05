"""The kubectl wrapper of the `Cluster` interface.

Deployments are named `namespace/name`. Every call takes the cluster lock check and the owner check
before it runs a command, and the context is always `kind-<cluster>`, never the current one.
"""

import json
from datetime import UTC, datetime

from .cluster import Alert, Observation, Pod, State
from .docker import DockerCluster, Runner, require_lock, require_started, run
from .errors import FaultsError, NotFound
from .wait import wait_for as _wait_for

RESTARTED_AT = "kubectl.kubernetes.io/restartedAt"
_UNWRITTEN = "not implemented: owned by #1011"


def _pod(item: dict) -> Pod:
    meta = item["metadata"]
    return Pod(
        name=meta["name"],
        namespace=meta["namespace"],
        uid=meta["uid"],
        node=item.get("spec", {}).get("nodeName"),
        phase=item.get("status", {}).get("phase", "Unknown"),
        labels=meta.get("labels") or {},
    )


def _split(deployment: str) -> tuple[str, str]:
    namespace, _, name = deployment.partition("/")
    return namespace, name


class KubeCluster:
    def __init__(
        self,
        cluster: str = "dsy",
        runner: Runner = run,
        nodes: DockerCluster | None = None,
        poll_s: float = 1.0,
    ):
        self.cluster = cluster
        self.context = f"kind-{cluster}"
        self._run = runner
        self._nodes = nodes or DockerCluster(cluster, runner)
        self._poll_s = poll_s

    def _kubectl(self, *args: str) -> str:
        require_lock()
        require_started(self.cluster)
        done = self._run(["kubectl", f"--context={self.context}", *args])
        if done.returncode != 0:
            if "NotFound" in done.stderr or "not found" in done.stderr:
                raise NotFound("resource", " ".join(args))
            raise FaultsError(f"kubectl {' '.join(args)} failed: {done.stderr.strip()}")
        return done.stdout

    def pods(self, selector: str) -> list[Pod]:
        out = self._kubectl("get", "pods", "--all-namespaces", "-l", selector, "-o", "json")
        return [_pod(item) for item in json.loads(out)["items"]]

    def delete_pod(self, selector: str, grace: int | None) -> list[Pod]:
        pods = self.pods(selector)
        if not pods:
            raise NotFound("pod", selector)
        flags = [] if grace is None else [f"--grace-period={grace}"]
        if grace == 0:
            flags.append("--force")
        for pod in pods:
            self._kubectl(
                "delete", "pod", pod.name, f"--namespace={pod.namespace}", "--wait=false", *flags
            )
        return pods

    def _generation(self, deployment: str) -> int:
        namespace, name = _split(deployment)
        out = self._kubectl(
            "get",
            "deployment",
            name,
            f"--namespace={namespace}",
            "-o",
            "jsonpath={.metadata.generation}",
        )
        return int(out)

    def rollout_restart(self, deployment: str) -> int:
        namespace, name = _split(deployment)
        # `kubectl rollout restart` stamps the pod template to the second and refuses a second
        # restart inside it, so the same stamp is patched in at microsecond precision.
        stamp = datetime.now(UTC).isoformat(timespec="microseconds")
        patch = {"spec": {"template": {"metadata": {"annotations": {RESTARTED_AT: stamp}}}}}
        self._kubectl(
            "patch", "deployment", name, f"--namespace={namespace}", "-p", json.dumps(patch)
        )
        return self._generation(deployment)

    def scale(self, deployment: str, replicas: int) -> None:
        namespace, name = _split(deployment)
        self._kubectl(
            "scale", f"deployment/{name}", f"--namespace={namespace}", f"--replicas={replicas}"
        )

    def node_stop(self, node: str) -> None:
        self._nodes.node_stop(node)

    def node_start(self, node: str) -> None:
        self._nodes.node_start(node)

    def wait_for(self, state: State, deadline_s: float) -> Observation:
        return _wait_for(state, deadline_s, self._poll_s)

    def alerts(self) -> list[Alert]:
        raise NotImplementedError(_UNWRITTEN)

    def annotate(self, text: str) -> None:
        raise NotImplementedError(_UNWRITTEN)
