"""Reads `memory.events` of a cgroup, of a Docker container or of a pod on a cluster node.

A Docker container, the Temporal-only harness, is read with `docker exec`. A cluster node is read
with `kubectl exec` into its node-reader pod, which sees the node's cgroup tree read-only.

No metric carries the counter, and it is the only signal of a Temporal that is starved of memory
and wedges instead of being OOM killed. The `max` counter rises each time the cgroup reaches its
limit and has to reclaim, so a rising `max` with no `oom_kill` is a stall in the making.
"""

import subprocess

from . import nodereader

TIMEOUT_S = 20.0
# A container sees its own cgroup as the root of its cgroup namespace; the node-reader pod sees
# the cgroups of the node's pods below the node's root.
CONTAINER_FILE = "/sys/fs/cgroup/memory.events"
CGROUP_ROOT = "/sys/fs/cgroup"


class CgroupError(Exception):
    """The file could not be read, or held a line that is not `name count`."""


def parse_events(text: str) -> dict[str, int]:
    """The counters of a `memory.events` file: `low`, `high`, `max`, `oom`, `oom_kill` and more."""
    events: dict[str, int] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) != 2 or not parts[1].isdigit():
            raise CgroupError(f"not a memory.events line: {line!r}")
        events[parts[0]] = int(parts[1])
    if "max" not in events:
        raise CgroupError(f"no max counter in: {text!r}")
    return events


def read_events(
    target: str, path: str = CONTAINER_FILE, *, on_node: bool = False
) -> dict[str, int]:
    """The counters of `path` as seen from inside the Docker container `target`, or from the
    node-reader pod on the cluster node `target` when `on_node`."""
    read = exec_on_node if on_node else exec_in
    return parse_events(read(target, "cat", path))


def parse_stat(text: str) -> dict[str, int]:
    """The counters of a `memory.stat` file, `anon` being the memory a process cannot give back."""
    return {k: int(v) for k, v in (line.split() for line in text.splitlines() if line.strip())}


def node_event_files(node: str) -> list[str]:
    """The `memory.events` files below the pod cgroups of a cluster node, pod level and container
    level. The counter rises on the pod's file only when a container's limit equals its pod's, so
    a caller reads both levels."""
    found = exec_on_node(
        node, "find", CGROUP_ROOT, "-maxdepth", "6", "-name", "memory.events", "-path", "*pod*"
    )
    return sorted(found.split())


def exec_in(container: str, *command: str) -> str:
    try:
        done = subprocess.run(
            ["docker", "exec", container, *command],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        raise CgroupError(f"docker exec {container} timed out after {TIMEOUT_S} s") from e
    if done.returncode != 0:
        raise CgroupError(f"docker exec {container} {' '.join(command)}: {done.stderr.strip()}")
    return done.stdout


def exec_on_node(node: str, *command: str) -> str:
    try:
        return nodereader.exec_on(node, *command)
    except OSError as e:
        raise CgroupError(f"{node} {' '.join(command)}: {e}") from e
