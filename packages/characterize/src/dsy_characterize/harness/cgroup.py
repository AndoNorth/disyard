"""Reads `memory.events` of a cgroup, of a Docker container or of a pod on a cluster node.

The Temporal-only harness reads its Docker containers from the host's cgroup tree. A cluster node
is read with `kubectl exec` into its node-reader pod, which sees the node's cgroup tree read-only.

No metric carries the counter, and it is the only signal of a Temporal that is starved of memory
and wedges instead of being OOM killed. The `max` counter rises each time the cgroup reaches its
limit and has to reclaim, so a rising `max` with no `oom_kill` is a stall in the making.
"""

import subprocess
from pathlib import Path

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


def container_dir(container: str) -> Path:
    """The host directory of the cgroup of a local Docker container, found through its main
    process. Reading the files there runs nothing inside the container: a process that
    `docker exec` starts joins the container's cgroup, and in a cgroup held at its limit the
    kernel can kill that process before it prints."""
    pid = exec_docker("inspect", "-f", "{{.State.Pid}}", container).strip()
    if pid in ("", "0"):
        raise CgroupError(f"container {container} is not running")
    try:
        lines = (Path("/proc") / pid / "cgroup").read_text().splitlines()
    except OSError as e:
        raise CgroupError(f"cgroup of container {container} (pid {pid}): {e}") from e
    # A cgroup v2 host lists one line, `0::<path>`, relative to the reader's cgroup namespace.
    unified = [line.removeprefix("0::") for line in lines if line.startswith("0::")]
    if len(unified) != 1 or ".." in unified[0]:
        raise CgroupError(f"no cgroup v2 path under the host root for {container}: {lines!r}")
    return Path(CGROUP_ROOT) / unified[0].lstrip("/")


def read_container(container: str) -> tuple[dict[str, int], dict[str, int]]:
    """The `memory.events` and `memory.stat` counters of a local Docker container, read from the
    host."""
    directory = container_dir(container)
    try:
        events = (directory / "memory.events").read_text()
        stat = (directory / "memory.stat").read_text()
    except OSError as e:
        raise CgroupError(f"cgroup of container {container} at {directory}: {e}") from e
    return parse_events(events), parse_stat(stat)


def exec_docker(*args: str) -> str:
    try:
        done = subprocess.run(
            ["docker", *args], capture_output=True, text=True, timeout=TIMEOUT_S, check=False
        )
    except subprocess.TimeoutExpired as e:
        raise CgroupError(f"docker {' '.join(args)} timed out after {TIMEOUT_S} s") from e
    if done.returncode != 0:
        # An exec killed inside its container exits 137 and prints nothing, so the exit code and
        # both streams are all a caller can tell it by.
        raise CgroupError(
            f"docker {' '.join(args)}: exit {done.returncode}, "
            f"stderr {done.stderr.strip()[-500:]!r}, stdout {done.stdout.strip()[-500:]!r}"
        )
    return done.stdout


def exec_in(container: str, *command: str) -> str:
    return exec_docker("exec", container, *command)


def exec_on_node(node: str, *command: str) -> str:
    try:
        return nodereader.exec_on(node, *command)
    except OSError as e:
        raise CgroupError(f"{node} {' '.join(command)}: {e}") from e
