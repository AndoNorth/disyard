"""Why a soak run stops before its length, and the monitor loop that tells.

An abort is an infrastructure cause recorded with its evidence and never counted as a failure of
the system under test. Each minute the monitor reads the host and stops the run when the host can
no longer carry a valid reading: its available memory under a floor, a volume over the disk-full
line, its clock jumping because it slept or was set, or its Docker daemon restarting or not
answering. It also reads the OOM kills and the `memory.events` `max` counter of each long-lived
component for the limit detector and for C5, and keeps every reading in the run folder.
"""

import json
import math
import os
import re
import socket
import subprocess
import time
from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import yaml

from ..harness import limit as limit_detector
from ..harness import nodereader
from ..report.flags import MEMORY_FLOOR_MIB, parse_available_mib
from ..report.layout import RunFolder

ROOT = Path(__file__).resolve().parents[5]


class SoakAbort(Exception):
    """The run cannot go on and says why. `evidence` is what the result's `abort.evidence` lists."""

    def __init__(self, evidence: list[str]):
        super().__init__("; ".join(evidence))
        self.evidence = evidence


def slot_drift(started: Mapping[str, int], now: Mapping[str, int]) -> list[str]:
    """The pools whose replica count is no longer the one read at the start. A run that changes its
    slot count mid-way measures two systems, so any change aborts it."""
    return [
        f"slots drifted: {pool} had {started.get(pool, 0)} at the start and {now.get(pool, 0)} now"
        for pool in sorted(set(started) | set(now))
        if started.get(pool, 0) != now.get(pool, 0)
    ]


def check_slots(started: Mapping[str, int], now: Mapping[str, int]) -> None:
    drift = slot_drift(started, now)
    if drift:
        raise SoakAbort(drift)


# Under half the floor that flags a characterization report `memory_pressure`, the kernel has
# little left to reclaim, and its OOM killer may pick a node container or the Docker daemon, which
# ends the run for a cause outside the platform. A starting threshold that the rehearsal tunes.
HOST_MEMORY_FLOOR_MIB = MEMORY_FLOOR_MIB / 2
VOLUME_FULL_PCT = limit_detector.DISK_FULL_PCT
PING_TIMEOUT_S = 20.0


def shortest_heartbeat_s(pools: Path = ROOT / "contracts/temporal/pools.yaml") -> int:
    """The shortest heartbeat timeout of the pools. Temporal times a heartbeat by the time of day,
    so when the host wakes from a sleep this long every running task times out at once."""
    return min(p["heartbeat_s"] for p in yaml.safe_load(pools.read_text())["pools"].values())


CLOCK_JUMP_S = shortest_heartbeat_s()


@dataclass(frozen=True)
class HostReading:
    """One reading of the host.

    `mono_s` is the run's clock, which stands still while the host sleeps, and `wall_s` the time
    of day, which a wake or a clock change moves on. `daemon` is the Docker daemon's process as
    `pid@start`, None when it has no process, and `daemon_answers` whether it replied on its
    socket. A figure that could not be read is None or left out of `volumes_pct`."""

    mono_s: float
    wall_s: float
    available_mib: float | None
    volumes_pct: Mapping[str, int]
    daemon: str | None
    daemon_answers: bool


def host_aborts(start: HostReading, previous: HostReading | None, now: HostReading) -> list[str]:
    """The reasons the host can no longer carry the run, empty for a healthy reading. `start` is
    the run's first reading and `previous` the one before `now`."""
    found = []
    if now.available_mib is not None and now.available_mib < HOST_MEMORY_FLOOR_MIB:
        found.append(
            f"host out of memory: {now.available_mib:.0f} MiB available, under the floor of "
            f"{HOST_MEMORY_FLOOR_MIB:.0f} MiB"
        )
    found += [
        f"volume {name} at {pct} percent, over {VOLUME_FULL_PCT}"
        for name, pct in sorted(now.volumes_pct.items())
        if pct > VOLUME_FULL_PCT
    ]
    if previous is not None:
        jump = (now.wall_s - previous.wall_s) - (now.mono_s - previous.mono_s)
        if abs(jump) >= CLOCK_JUMP_S:
            found.append(
                f"clock jump: the time of day moved {jump:+.0f} s against the run's clock between "
                "two readings, so the host slept or its clock was set"
            )
    if start.daemon is not None and now.daemon != start.daemon:
        found.append(
            f"Docker daemon restarted: process {start.daemon} at the start, "
            f"{now.daemon or 'none'} now"
        )
    if not now.daemon_answers:
        found.append(
            f"Docker daemon not answering: no reply on its socket within {PING_TIMEOUT_S:.0f} s"
        )
    return found


def volume_pct(path: Path) -> int:
    """The used share of the filesystem holding `path`, rounded up as `df` prints it: the space
    kept for root counts as neither used nor available."""
    fs = os.statvfs(path)
    used = fs.f_blocks - fs.f_bfree
    usable = used + fs.f_bavail
    return math.ceil(used * 100 / usable) if usable else 0


@dataclass(frozen=True)
class Daemon:
    """The Docker daemon of the cluster's nodes, by its socket. The daemon writes its pid file
    beside its socket, rootless or not."""

    socket: Path

    def identity(self, proc: Path = Path("/proc")) -> str | None:
        try:
            pid = int(self.socket.with_name("docker.pid").read_text().strip())
            stat = (proc / str(pid) / "stat").read_text()
        except (OSError, ValueError):
            return None
        # A restart can reuse the pid, so the process start time, field 22 of stat, goes with it.
        # The fields are counted after the command name, which is in parentheses.
        return f"{pid}@{stat.rsplit(')', 1)[1].split()[19]}"

    def answers(self, timeout_s: float = PING_TIMEOUT_S) -> bool:
        """Whether the daemon replies to `/_ping`. A paused daemon still accepts the connection
        and never replies."""
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
                conn.settimeout(timeout_s)
                conn.connect(str(self.socket))
                conn.sendall(b"GET /_ping HTTP/1.0\r\nHost: docker\r\n\r\n")
                status = conn.recv(64).split(b"\r\n", 1)[0].split()
        except OSError:
            return False
        return len(status) >= 2 and status[1] == b"200"


class HostReader:
    """Reads the host: available memory, the named volumes, the Docker daemon and both clocks."""

    def __init__(
        self,
        volumes: Mapping[str, Path],
        daemon: Daemon | None,
        *,
        meminfo: Path = Path("/proc/meminfo"),
        mono: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
    ):
        self.volumes, self.daemon, self.meminfo = volumes, daemon, meminfo
        self.mono, self.wall = mono, wall

    def __call__(self) -> HostReading:
        # Both clocks first and together: the daemon's reply can take its whole timeout.
        mono_s, wall_s = self.mono(), self.wall()
        try:
            available = parse_available_mib(self.meminfo.read_text())
        except (OSError, ValueError):
            available = None
        volumes = {}
        for name, path in self.volumes.items():
            try:
                volumes[name] = volume_pct(path)
            except OSError:
                continue
        return HostReading(
            mono_s=mono_s,
            wall_s=wall_s,
            available_mib=available,
            volumes_pct=volumes,
            daemon=self.daemon.identity() if self.daemon else None,
            daemon_answers=self.daemon.answers() if self.daemon else True,
        )


KUBE_CONTEXT = nodereader.KUBE_CONTEXT
TIMEOUT_S = 30.0
EVENTS_SCRIPT = (
    "find /sys/fs/cgroup -maxdepth 6 -name memory.events -path '*pod*' "
    "-exec grep -H '^max ' {} +; true"
)
# The systemd cgroup driver writes a pod's uid with underscores, the cgroupfs driver with dashes.
POD_UID = re.compile(r"pod([0-9a-f]{8}(?:[-_][0-9a-f]{4}){3}[-_][0-9a-f]{12})")
EVENTS_LINE = re.compile(r"(.+/memory\.events):max (\d+)")


def parse_events_max(output: str) -> dict[str, int]:
    """The `max` counter of each pod by uid, from `grep -H '^max '` lines over its pod and container
    cgroups. The counter is summed over a pod's files: a pod held at its pod-level limit counts in
    the pod's file and not in its containers', so a rise in any file is a rise of the pod."""
    totals: defaultdict[str, int] = defaultdict(int)
    for line in output.splitlines():
        found = EVENTS_LINE.fullmatch(line)
        if not found:
            raise ValueError(f"not a grep -H max line of memory.events: {line!r}")
        uid = POD_UID.search(found[1])
        if uid:
            totals[uid[1].replace("_", "-")] += int(found[2])
    return dict(totals)


def watched(namespace: str) -> bool:
    """Every namespace of the platform and its stores, apart from the readers the monitor uses."""
    return namespace.startswith("dsy-") and namespace != nodereader.NAMESPACE


def component(pod: dict) -> str:
    """The long-lived component a pod belongs to: its app name, with its part when a chart splits
    one app into several, as Temporal does."""
    labels = pod["metadata"].get("labels", {})
    name = labels.get("app.kubernetes.io/name") or labels.get("app")
    if not name:
        return pod["metadata"]["name"]
    part = labels.get("app.kubernetes.io/component")
    return f"{name}-{part}" if part else name


def _epoch(stamp: str) -> float:
    return datetime.fromisoformat(stamp).timestamp()


def oom_killed_since(pod: dict, since_wall_s: float) -> bool:
    """Whether a container of the pod was terminated by the OOM killer at or after `since_wall_s`;
    a kill from before the run is not the run's."""
    for status in pod.get("status", {}).get("containerStatuses", []):
        for state in (status.get("lastState", {}), status.get("state", {})):
            ended = state.get("terminated", {})
            if ended.get("reason") != "OOMKilled":
                continue
            finished = ended.get("finishedAt")
            if finished is None or _epoch(finished) >= since_wall_s:
                return True
    return False


def read_pods() -> list[dict]:
    done = subprocess.run(
        ["kubectl", "--context", KUBE_CONTEXT, "get", "pods", "-A", "-o", "json"],
        capture_output=True,
        text=True,
        timeout=TIMEOUT_S,
        check=False,
    )
    if done.returncode != 0:
        raise OSError(f"kubectl get pods: {done.stderr.strip()}")
    return json.loads(done.stdout)["items"]


def read_events_max() -> tuple[dict[str, int], list[str]]:
    """The `max` counter of every pod of every node by uid, through each node's reader pod, with
    the nodes that could not be read."""
    try:
        nodes, readers = nodereader.node_names(), nodereader.reader_pods()
    except OSError as error:
        return {}, [f"memory.events: {error}"]
    counters: dict[str, int] = {}
    errors = []
    for node in nodes:
        if node not in readers:
            errors.append(f"memory.events: {node}: no running node-reader pod")
            continue
        try:
            counters |= parse_events_max(
                nodereader.exec_in_pod(readers[node], "sh", "-c", EVENTS_SCRIPT)
            )
        except (OSError, ValueError) as error:
            errors.append(f"memory.events: {node}: {error}")
    return counters, errors


HOST_LOG = "monitor/host.jsonl"
COMPONENTS_LOG = "monitor/components.jsonl"
SETUP = "monitor/setup.json"


class Monitor:
    """The runner's `monitor` port. Each call reads the host and raises `SoakAbort` with the
    reasons when the host can no longer carry the run, and otherwise returns a sample of each
    long-lived component for the limit detector. Each reading is written to the run folder before
    it is judged, so an abort keeps the readings that caused it.

    A sample carries the component's OOM kills and its `memory.events` `max` counter. Its
    completion and in-flight counts are zero, so the detector's stall rule, whose floor is the rate
    of the Temporal-only harness, is not applied to the soak, whose throughput C12 judges;
    heartbeat timeouts are the `DsyHeartbeatTimeoutStorm` alert that C10 reads. A component's
    counter is the sum over every pod it has had in the run, so a pod replaced by a disruption
    keeps its last count and a rise is never hidden by a new pod starting at zero."""

    def __init__(
        self,
        folder: RunFolder,
        read_host: Callable[[], HostReading],
        read_pods: Callable[[], list[dict]] = read_pods,
        read_events: Callable[[], tuple[dict[str, int], list[str]]] = read_events_max,
    ):
        self.folder = folder
        (folder.path / HOST_LOG).parent.mkdir(exist_ok=True)
        self.read_host, self.read_pods, self.read_events = read_host, read_pods, read_events
        self.start: HostReading | None = None
        self.previous: HostReading | None = None
        self.counters: defaultdict[str, dict[str, int]] = defaultdict(dict)

    def __call__(self) -> dict[str, limit_detector.Sample]:
        reading = self.read_host()
        self.folder.append_line(HOST_LOG, asdict(reading))
        start = self.start or reading
        reasons = host_aborts(start, self.previous, reading)
        self.start, self.previous = start, reading
        if reasons:
            raise SoakAbort(reasons)
        return self.components(reading.mono_s - start.mono_s, reading.wall_s)

    def components(self, t_s: float, wall_s: float) -> dict[str, limit_detector.Sample]:
        errors: list[str] = []
        try:
            pods = [p for p in self.read_pods() if watched(p["metadata"]["namespace"])]
        except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as error:
            pods, errors = [], [f"pods: {error}"]
        counters, failed = self.read_events()
        errors += failed
        killed = {component(p) for p in pods if oom_killed_since(p, self.start.wall_s)}
        for pod in pods:
            uid = pod["metadata"]["uid"]
            if uid in counters:
                self.counters[component(pod)][uid] = counters[uid]
        samples = {
            name: limit_detector.Sample(
                t=t_s,
                completed=0,
                in_flight=0,
                memory_max=sum(self.counters[name].values()),
                oom_killed=name in killed,
            )
            for name in sorted({component(p) for p in pods})
        }
        self.folder.append_line(
            COMPONENTS_LOG,
            {
                "t_s": t_s,
                "wall_s": wall_s,
                "components": {
                    name: {"memory_events_max": s.memory_max, "oom_killed": s.oom_killed}
                    for name, s in samples.items()
                },
                "errors": errors,
            },
        )
        return samples


def component_evidence(folder: Path) -> dict[str, dict]:
    """What the monitor saw of each component over a run, in the shape C5 reads: its
    `memory.events` `max` as `[time of day, counter]` pairs, the time scale of a Prometheus range,
    and whether it was OOM killed during the run."""
    log = folder / COMPONENTS_LOG
    found: dict[str, dict] = {}
    if not log.exists():
        return found
    for line in log.read_text().splitlines():
        reading = json.loads(line)
        for name, seen in reading["components"].items():
            entry = found.setdefault(name, {"memory_events_max": [], "oom_killed": False})
            entry["memory_events_max"].append([reading["wall_s"], seen["memory_events_max"]])
            entry["oom_killed"] |= seen["oom_killed"]
    return found


def docker_daemon(run: Callable = subprocess.run) -> Daemon | None:
    """The daemon of the current Docker context, or None when its endpoint is not a local socket."""
    try:
        done = run(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    host = done.stdout.strip() if done.returncode == 0 else ""
    return Daemon(Path(host.removeprefix("unix://"))) if host.startswith("unix://") else None


def docker_root(run: Callable = subprocess.run) -> Path | None:
    """Where the daemon keeps its containers, so the kind nodes' disks."""
    try:
        done = run(
            ["docker", "info", "--format", "{{.DockerRootDir}}"],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    root = done.stdout.strip() if done.returncode == 0 else ""
    return Path(root) if root else None


def nearest_existing(path: Path) -> Path:
    return next(p for p in [path, *path.parents] if p.exists())


def store_volume(preset: str, presets: Path = ROOT / "deploy/presets") -> Path:
    """The host folder the infra node mounts for the stores' persistent volumes."""
    data_dir = yaml.safe_load((presets / f"{preset}.yaml").read_text())["host"]["data_dir"]
    return nearest_existing(Path(data_dir).expanduser())


def live_monitor(folder: RunFolder, preset: str) -> Monitor:
    """The monitor of a run on the cluster: the kind nodes' disks, the stores' volumes and the run
    folder, the Docker daemon of the current context, and the pods through kubectl and the node
    readers. What could not be found to watch is written to `monitor/setup.json`."""
    daemon = docker_daemon()
    volumes = {"stores": store_volume(preset), "evidence": folder.path}
    unwatched = []
    nodes = docker_root()
    if nodes is None:
        unwatched.append("nodes: the Docker root directory could not be read")
    else:
        volumes = {"nodes": nodes, **volumes}
    if daemon is None:
        unwatched.append("daemon: the Docker context has no local socket")
    folder.write_json(
        SETUP,
        {
            "volumes": {name: str(path) for name, path in volumes.items()},
            "daemon": str(daemon.socket) if daemon else None,
            "unwatched": unwatched,
        },
    )
    return Monitor(folder, HostReader(volumes, daemon))
