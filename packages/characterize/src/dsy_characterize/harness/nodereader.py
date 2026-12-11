"""Runs a command on a cluster node through the node-reader pod on it.

The reader is the DaemonSet of deploy/node-reader, which mounts the node's `/sys/fs/cgroup`
read-only.
It is how the harness reaches a node's cgroups without a node container to `docker exec` into, so
the same read works on kind and on a managed cluster.
"""

import json
import subprocess

KUBE_CONTEXT = "kind-dsy"
NAMESPACE = "dsy-node-reader"
SELECTOR = "app=node-reader"
CONTAINER = "reader"
TIMEOUT_S = 20.0


class NodeReaderError(OSError):
    """A node has no running reader, or `kubectl` could not run the command in it."""


def _kubectl(*args: str) -> str:
    command = ["kubectl", "--context", KUBE_CONTEXT, *args]
    try:
        done = subprocess.run(
            command, capture_output=True, text=True, timeout=TIMEOUT_S, check=False
        )
    except subprocess.TimeoutExpired as e:
        raise NodeReaderError(f"{' '.join(command)} timed out after {TIMEOUT_S} s") from e
    if done.returncode != 0:
        raise NodeReaderError(f"{' '.join(command)}: {done.stderr.strip()}")
    return done.stdout


def node_names() -> list[str]:
    items = json.loads(_kubectl("get", "nodes", "-o", "json"))["items"]
    return sorted(i["metadata"]["name"] for i in items)


def reader_pods() -> dict[str, str]:
    """The running reader pod of each node, by node name."""
    items = json.loads(_kubectl("-n", NAMESPACE, "get", "pods", "-l", SELECTOR, "-o", "json"))[
        "items"
    ]
    return {
        i["spec"]["nodeName"]: i["metadata"]["name"]
        for i in items
        if i["status"].get("phase") == "Running" and i["spec"].get("nodeName")
    }


def exec_on(node: str, *command: str) -> str:
    try:
        pod = reader_pods()[node]
    except KeyError:
        raise NodeReaderError(f"no running node-reader pod on node {node}") from None
    return exec_in_pod(pod, *command)


def exec_in_pod(pod: str, *command: str) -> str:
    return _kubectl("-n", NAMESPACE, "exec", pod, "-c", CONTAINER, "--", *command)
