"""The docker wrapper of the `Cluster` interface: stop and start one node container, or the mirror.

A node is touched only when it carries the label kind sets for the cluster this wrapper was told to
drive, the mirror only when it carries the registry role label ctlptl sets, and only when the
cluster is one `just up` started.
"""

import os
import subprocess
from collections.abc import Callable
from pathlib import Path

from .errors import FaultsError, LockNotHeld, NotFound

NODE_LABEL = "io.x-k8s.kind.cluster"
MIRROR_LABEL = "dev.tilt.ctlptl.role"
LOCK_ENV = "DSY_CLUSTER_LOCK_HELD"

Runner = Callable[[list[str]], subprocess.CompletedProcess]


class ForeignCluster(FaultsError):
    """The cluster or container is not one this host started for the run, so nothing was touched."""


def run(argv: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True)


def require_lock() -> None:
    if not os.environ.get(LOCK_ENV):
        raise LockNotHeld(f"{LOCK_ENV} is not set, take /tmp/dsy-cluster.lock before injecting")


def require_started(cluster: str) -> None:
    """Refuses a cluster whose owner record `just up` writes is missing."""
    state = os.environ.get("DSY_STATE_DIR") or str(
        Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "disyard"
    )
    if not (Path(state) / "cluster.owner").is_file():
        raise ForeignCluster(f"cluster {cluster!r} has no owner record, it was not started here")


class DockerCluster:
    def __init__(self, cluster: str = "dsy", runner: Runner = run):
        self.cluster = cluster
        self._run = runner

    def _label(self, container: str, key: str) -> str | None:
        done = self._run(
            ["docker", "inspect", "--format", f'{{{{ index .Config.Labels "{key}" }}}}', container]
        )
        if done.returncode != 0:
            return None
        return done.stdout.strip()

    def _act(self, verb: str, container: str, kind: str, key: str, expected: str) -> None:
        require_lock()
        require_started(self.cluster)
        label = self._label(container, key)
        if label is None:
            raise NotFound(kind, container)
        if label != expected:
            raise ForeignCluster(
                f"container {container!r} carries {key}={label!r}, not {expected!r}"
            )
        done = self._run(["docker", verb, container])
        if done.returncode != 0:
            raise FaultsError(f"docker {verb} {container} failed: {done.stderr.strip()}")

    def node_stop(self, node: str) -> None:
        self._act("stop", node, "node", NODE_LABEL, self.cluster)

    def node_start(self, node: str) -> None:
        self._act("start", node, "node", NODE_LABEL, self.cluster)

    def mirror_stop(self, name: str) -> None:
        self._act("stop", name, "mirror", MIRROR_LABEL, "registry")

    def mirror_start(self, name: str) -> None:
        self._act("start", name, "mirror", MIRROR_LABEL, "registry")
