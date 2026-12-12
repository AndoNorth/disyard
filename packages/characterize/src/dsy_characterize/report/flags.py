"""The environment flags of a run: what the host and the cluster did that a reader of the numbers
must know. Each flag is a pure function of a recorded reading, and the readers take the readings
from the machine.

`memory_pressure` host available memory fell under `MEMORY_FLOOR_MIB` during the run,
`shared_daemon` the Docker daemon holds containers the cluster did not start,
`cpu_throttled` the CPU throttling counter of a cluster node, pod or container cgroup rose,
`cpu_oversubscribed` the preset's node CPU limits add up to more than the host's CPUs,
`slots_drifted` a Deployment's replica count at the end differs from the count the run expects:
the counts a point states in `expected_replicas.json` of its run folder, else the counts read at
the start of the run. A point that scales pools on purpose writes the file: one JSON object from
`<namespace>/<deployment>`, as `parse_replicas` keys them, to the replica count it leaves running,
such as `{"dsy-workers/simulate": 2}`. A bare name reads as a deployment that is gone.
`single_run` is set by `repeats.summarize`.
"""

import json
import re
import subprocess
import threading
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import TypeVar

import yaml

from ..harness import nodereader
from ..harness.preflight import CLUSTER_CONTAINER
from ..model import Flag
from .layout import WORKING_COPY, RunFolder

# Docker, the shell and the page cache of a 23.5 GiB host that holds an 18.5 GiB cluster need about
# this much; below it the kernel reclaims from the cluster and a measurement slows for that reason.
MEMORY_FLOOR_MIB = 1024.0
KUBE_CONTEXT = nodereader.KUBE_CONTEXT
CPU_STAT = "/sys/fs/cgroup/cpu.stat"
CGROUP_ROOT = "/sys/fs/cgroup"
EXPECTED_REPLICAS = "expected_replicas.json"
TIMEOUT_S = 30.0

T = TypeVar("T")


def memory_pressure(available_mib: Iterable[float], floor_mib: float = MEMORY_FLOOR_MIB) -> bool:
    return any(a < floor_mib for a in available_mib)


def foreign_containers(names: Iterable[str]) -> list[str]:
    """The containers of the daemon that are not nodes or the registry of the cluster."""
    return sorted(n for n in names if not CLUSTER_CONTAINER.match(n))


def shared_daemon(names: Iterable[str]) -> bool:
    return bool(foreign_containers(names))


def throttled_containers(before: Mapping[str, int], after: Mapping[str, int]) -> list[str]:
    """The cgroups whose `nr_throttled` rose between two readings. One read at only one end is left
    out: a reading that is missing is not a counter that held still."""
    return sorted(n for n in before.keys() & after.keys() if after[n] > before[n])


def cpu_throttled(before: Mapping[str, int], after: Mapping[str, int]) -> bool:
    return bool(throttled_containers(before, after))


def preset_cpu_limits(preset: str, presets: Path = WORKING_COPY / "deploy/presets") -> float:
    """The CPUs the nodes of the preset may use together, read from its file."""
    nodes = yaml.safe_load((presets / f"{preset}.yaml").read_text())["nodes"]
    return float(sum(n["count"] * n["cpus"] for n in nodes))


def cpu_oversubscribed(
    preset: str, host_cores: int, presets: Path = WORKING_COPY / "deploy/presets"
) -> bool:
    return preset_cpu_limits(preset, presets) > host_cores


def drifted_deployments(expected: Mapping[str, int], after: Mapping[str, int]) -> list[str]:
    """The expected deployments whose replica count at the end differs, or that are gone."""
    return sorted(n for n, count in expected.items() if after.get(n) != count)


def slots_drifted(expected: Mapping[str, int], after: Mapping[str, int]) -> bool:
    return bool(drifted_deployments(expected, after))


def parse_available_mib(meminfo: str) -> float:
    found = re.search(r"^MemAvailable:\s*(\d+) kB", meminfo, re.M)
    if not found:
        raise ValueError("no MemAvailable line in the meminfo text")
    return int(found.group(1)) / 1024


def parse_nr_throttled(cpu_stat: str) -> int:
    found = re.search(r"^nr_throttled (\d+)$", cpu_stat, re.M)
    if not found:
        raise ValueError("no nr_throttled line in the cpu.stat text")
    return int(found.group(1))


def parse_throttled_lines(output: str) -> dict[str, int]:
    """`path -> nr_throttled` from `grep -H '^nr_throttled'` lines, `<path>:nr_throttled <n>`."""
    counts = {}
    for line in output.splitlines():
        found = re.fullmatch(r"(.+/cpu\.stat):nr_throttled (\d+)", line)
        if not found:
            raise ValueError(f"not a grep -H nr_throttled line: {line!r}")
        counts[found.group(1)] = int(found.group(2))
    return counts


def parse_replicas(deployments: str) -> dict[str, int]:
    """`namespace/name` to `spec.replicas` from `kubectl get deployments -A -o json`."""
    items = json.loads(deployments)["items"]
    return {
        f"{i['metadata']['namespace']}/{i['metadata']['name']}": i["spec"].get("replicas", 1)
        for i in items
    }


def _run(command: list[str]) -> str:
    done = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT_S, check=False)
    if done.returncode != 0:
        raise OSError(f"{' '.join(command)}: {done.stderr.strip()}")
    return done.stdout


def read_available_mib() -> float:
    return parse_available_mib(Path("/proc/meminfo").read_text())


def read_containers() -> list[str]:
    return _run(["docker", "ps", "--format", "{{.Names}}"]).split()


def read_throttled() -> tuple[dict[str, int], list[str]]:
    """`nr_throttled` of each cluster node's cgroup root and of every pod and container cgroup
    below it, keyed `<node>:<path>`, with the nodes that could not be read.

    cgroup v2 counts a child's throttling only in the child's own `cpu.stat`, so a component held
    at its pod's CPU limit shows nowhere in the node's file while the node has CPU to spare. One
    exec into the node's reader pod reads a node's files, and a node that fails leaves a gap, not
    an empty set."""
    counts: dict[str, int] = {}
    errors: list[str] = []
    script = (
        f"grep -H '^nr_throttled' {CPU_STAT}; "
        f"find {CGROUP_ROOT} -maxdepth 6 -name cpu.stat -path '*pod*' "
        "-exec grep -H '^nr_throttled' {} +; true"
    )
    try:
        nodes = nodereader.node_names()
        pods = nodereader.reader_pods()
    except OSError as error:
        return counts, [f"throttled: {error}"]
    for node in nodes:
        if node not in pods:
            errors.append(f"throttled: {node}: no running node-reader pod")
            continue
        try:
            found = parse_throttled_lines(nodereader.exec_in_pod(pods[node], "sh", "-c", script))
        except (OSError, ValueError) as error:
            errors.append(f"throttled: {node}: {error}")
            continue
        if CPU_STAT not in found:
            # The script ends in `true` so a pod that vanishes mid-read is not an error, which
            # also hides a node whose files cannot be read at all, so the root file is the check.
            errors.append(f"throttled: {node}: no {CPU_STAT} counter in its output")
        counts.update({f"{node}:{path}": n for path, n in found.items()})
    return counts, errors


def read_replicas() -> dict[str, int]:
    return parse_replicas(
        _run(["kubectl", "--context", KUBE_CONTEXT, "get", "deployments", "-A", "-o", "json"])
    )


class Observer:
    """Watches one run: host memory every `interval_s`, and the daemon, throttling and replica
    counts at the start and the end. `flags` is read after `stop`.

    A reading that fails is recorded under `errors` and sets no flag, so it shows in the raw data
    that the flag could not be judged and is never mistaken for a quiet host."""

    def __init__(
        self,
        folder: RunFolder,
        preset: str,
        host_cores: int,
        interval_s: float = 10.0,
        *,
        available: Callable[[], float] = read_available_mib,
        containers: Callable[[], list[str]] = read_containers,
        throttled: Callable[[], tuple[dict[str, int], list[str]]] = read_throttled,
        replicas: Callable[[], dict[str, int]] = read_replicas,
        presets: Path = WORKING_COPY / "deploy/presets",
    ):
        self._folder = folder
        self._preset = preset
        self._cores = host_cores
        self._interval_s = interval_s
        self._available = available
        self._containers = containers
        self._throttled = throttled
        self._replicas = replicas
        self._presets = presets
        self._samples: list[float] = []
        self._errors: list[str] = []
        self._stopped = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._names: set[str] = set()
        self._throttled_before: dict[str, int] = {}
        self._replicas_before: dict[str, int] = {}
        self.flags: list[Flag] = []

    def _try(self, what: str, read: Callable[[], T], default: T) -> T:
        try:
            return read()
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
            self._errors.append(f"{what}: {error}")
            return default

    def _read_expected(self) -> dict[str, int] | None:
        """The counts a point states for its run, or None when it states none."""
        stated = self._folder.path / EXPECTED_REPLICAS
        return json.loads(stated.read_text()) if stated.exists() else None

    def _read_throttled(self) -> dict[str, int]:
        counts, errors = self._try("throttled", self._throttled, ({}, []))
        self._errors.extend(errors)
        return counts

    def start(self) -> "Observer":
        names = self._try("containers", self._containers, [])
        self._names.update(names)
        self._throttled_before = self._read_throttled()
        self._replicas_before = self._try("replicas", self._replicas, {})
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stopped.set()
        self._thread.join()
        self._names.update(self._try("containers", self._containers, []))
        throttled_after = self._read_throttled()
        replicas_after = self._try("replicas", self._replicas, {})
        stated = self._try("expected replicas", self._read_expected, None)
        expected = self._replicas_before if stated is None else stated
        flags: list[Flag] = []
        if memory_pressure(self._samples):
            flags.append("memory_pressure")
        if shared_daemon(self._names):
            flags.append("shared_daemon")
        if cpu_throttled(self._throttled_before, throttled_after):
            flags.append("cpu_throttled")
        if cpu_oversubscribed(self._preset, self._cores, self._presets):
            flags.append("cpu_oversubscribed")
        if expected and replicas_after and slots_drifted(expected, replicas_after):
            flags.append("slots_drifted")
        self.flags = flags
        self._folder.write_json(
            "environment.json",
            {
                "flags": flags,
                "available_mib_min": min(self._samples, default=None),
                "containers": sorted(self._names),
                "foreign_containers": foreign_containers(self._names),
                "nr_throttled": {"before": self._throttled_before, "after": throttled_after},
                "replicas": {
                    "before": self._replicas_before,
                    "expected": expected,
                    "after": replicas_after,
                },
                "errors": self._errors,
            },
        )

    def __enter__(self) -> "Observer":
        return self.start()

    def __exit__(self, *_: object) -> None:
        self.stop()

    def _sample(self) -> None:
        value = self._try("available memory", self._available, None)
        if value is not None:
            self._samples.append(value)

    def _loop(self) -> None:
        self._sample()
        while not self._stopped.wait(self._interval_s):
            self._sample()
        self._sample()
