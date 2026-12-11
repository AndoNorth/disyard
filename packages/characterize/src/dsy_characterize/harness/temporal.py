"""Temporal and Postgres in throwaway containers, started the way spike S3b ran them.

The server settings come from the chart values of the product (`deploy/temporal/values.json`),
read and not copied: shard count, connection pool and the two cache keys of the dynamic config.
The container limits are parameters. Nothing here starts a cluster. The containers carry a label
of the run, and leaving the stack removes every container and the network with that label.
"""

import json
import secrets
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dsy_itest import image_ref
from temporalio.api.workflowservice.v1 import RegisterNamespaceRequest
from temporalio.client import Client

from . import cgroup
from .limit import Sample

ROOT = Path(__file__).resolve().parents[5]
VALUES = ROOT / "deploy/temporal/values.json"
LABEL = "dsy.dev/harness-run"
NAMESPACE = "default"
# Spike S3b kept finished workflows for a day.
RETENTION_S = 86400
POSTGRES_DATA = "/var/lib/postgresql/data"
STARTUP_TIMEOUT_S = 120.0
SERVICES = ("frontend", "history", "matching", "worker")


class StackError(RuntimeError):
    pass


@dataclass(frozen=True)
class Limits:
    """The container limits of a row. `temporal_swap_mib` of None is Docker's default allowance
    (swap as large as the memory limit), the setting under which a starved Temporal wedged in
    spike S3b instead of being OOM killed. `capped_caches` applies the two dynamic-config keys
    of the chart; without them Temporal keeps its defaults."""

    temporal_mib: int = 2048
    postgres_mib: int = 1024
    temporal_cpus: float = 1.0
    postgres_cpus: float = 1.0
    capped_caches: bool = True
    temporal_swap_mib: int | None = None

    @property
    def variant(self) -> str:
        caps = "both cache keys capped" if self.capped_caches else "default cache keys"
        size = (
            f"{self.temporal_mib // 1024} GiB"
            if self.temporal_mib % 1024 == 0
            else f"{self.temporal_mib} MiB"
        )
        return f"temporal {size}, {caps}"


@dataclass(frozen=True)
class Reading:
    """What one sample read from the two containers."""

    temporal: Sample
    postgres: Sample
    temporal_anon_mib: float
    postgres_anon_mib: float
    postgres_disk_mib: float


@dataclass
class Stack:
    run_id: str
    address: str
    temporal: str
    postgres: str
    limits: Limits
    postgres_password: str
    shards: int
    dynamic_config: dict = field(default_factory=dict)
    # What each container last read, kept for when it is gone. A cgroup's counters start at zero
    # with its container, and no volume is read before Postgres' first sample.
    _counters: dict[str, tuple[dict[str, int], dict[str, int]]] = field(
        default_factory=dict, init=False, repr=False
    )
    _disk: tuple[dict[str, int], float] = field(
        default_factory=lambda: ({}, 0.0), init=False, repr=False
    )

    def running(self, container: str) -> bool:
        return _docker("inspect", "-f", "{{.State.Running}}", container).strip() == "true"

    def read(self, t: float, completed: int, in_flight: int) -> Reading:
        """One sample of both containers. A container that is gone keeps what it last read and
        reads as OOM killed or not by its last state, so a dead Temporal still ends the run with
        a signal."""
        events, stat = self._read_counters(self.temporal)
        pg_events, pg_stat = self._read_counters(self.postgres)
        volumes, disk_mib = self._read_disk()
        return Reading(
            temporal=Sample(
                t, completed, in_flight, events["max"], self._oom_killed(self.temporal)
            ),
            postgres=Sample(
                t, completed, in_flight, pg_events["max"], self._oom_killed(self.postgres), volumes
            ),
            temporal_anon_mib=stat["anon"] / 2**20,
            postgres_anon_mib=pg_stat["anon"] / 2**20,
            postgres_disk_mib=disk_mib,
        )

    def _read_counters(self, container: str) -> tuple[dict[str, int], dict[str, int]]:
        try:
            self._counters[container] = cgroup.read_container(container)
        except cgroup.CgroupError:
            # The cgroup is removed with the container's last process.
            if self.running(container):
                raise
        return self._counters.get(container, ({"max": 0}, {"anon": 0}))

    def _read_disk(self) -> tuple[dict[str, int], float]:
        try:
            pct, size_bytes = _docker(
                "exec",
                self.postgres,
                "sh",
                "-c",
                f"df --output=pcent {POSTGRES_DATA} | tail -1; "
                "psql -U postgres -Atc 'select sum(pg_database_size(datname)) from pg_database'",
            ).split()
        except StackError:
            if self.running(self.postgres):
                raise
        else:
            self._disk = ({"postgres_data": int(pct.rstrip("%"))}, int(size_bytes) / 2**20)
        return self._disk

    def _oom_killed(self, container: str) -> bool:
        return _docker("inspect", "-f", "{{.State.OOMKilled}}", container).strip() == "true"


def chart_settings() -> dict:
    """The settings of the product's chart that a row reproduces."""
    values = json.loads(VALUES.read_text())["server"]
    stores = values["config"]["persistence"]["datastores"]
    return {
        "shards": values["config"]["persistence"]["numHistoryShards"],
        "max_conns": stores["default"]["sql"]["maxConns"],
        "max_idle_conns": stores["default"]["sql"]["maxIdleConns"],
        "dynamic_config": values["dynamicConfig"],
    }


def server_config(settings: dict, postgres: str, password: str) -> dict:
    def store(database: str) -> dict:
        return {
            "sql": {
                "pluginName": "postgres12",
                "databaseName": database,
                "connectAddr": f"{postgres}:5432",
                "connectProtocol": "tcp",
                "user": "postgres",
                "password": password,
                "maxConns": settings["max_conns"],
                "maxIdleConns": settings["max_idle_conns"],
            }
        }

    ports = {"frontend": 7233, "history": 7234, "matching": 7235, "worker": 7239}
    return {
        "log": {"stdout": True, "level": "warn"},
        "persistence": {
            "numHistoryShards": settings["shards"],
            "defaultStore": "default",
            "visibilityStore": "visibility",
            "datastores": {
                "default": store("temporal"),
                "visibility": store("temporal_visibility"),
            },
        },
        "global": {"membership": {"maxJoinDuration": "30s", "broadcastAddress": "127.0.0.1"}},
        "services": {
            name: {"rpc": {"grpcPort": port, "membershipPort": port - 300, "bindOnIP": "0.0.0.0"}}
            for name, port in ports.items()
        },
        "clusterMetadata": {
            "enableGlobalNamespace": False,
            "failoverVersionIncrement": 10,
            "masterClusterName": "active",
            "currentClusterName": "active",
            "clusterInformation": {
                "active": {
                    "enabled": True,
                    "initialFailoverVersion": 1,
                    "rpcName": "frontend",
                    "rpcAddress": "localhost:7233",
                }
            },
        },
        "dcRedirectionPolicy": {"policy": "noop"},
        "dynamicConfigClient": {
            "filepath": "/etc/temporal/harness/dynamic.yaml",
            "pollInterval": "10s",
        },
    }


@contextmanager
def stack(limits: Limits | None = None, run_id: str | None = None):
    """Starts Postgres and Temporal under `limits`, yields the `Stack` once a namespace answers,
    and removes every container, the network and the config files afterwards."""
    limits = limits or Limits()
    run_id = run_id or f"harness-{time.strftime('%Y%m%dT%H%M%S')}-{secrets.token_hex(3)}"
    settings = chart_settings()
    password = secrets.token_hex(12)
    names = {"postgres": f"{run_id}-postgres", "temporal": f"{run_id}-temporal"}
    config_dir = Path(tempfile.mkdtemp(prefix="dsy-harness-"))
    config_dir.chmod(0o755)
    dynamic = settings["dynamic_config"] if limits.capped_caches else {}
    (config_dir / "dynamic.yaml").write_text(yaml.safe_dump(dynamic) if dynamic else "{}\n")
    (config_dir / "server.yaml").write_text(
        yaml.safe_dump(server_config(settings, names["postgres"], password))
    )
    for f in config_dir.iterdir():
        f.chmod(0o644)
    label = ["--label", f"{LABEL}={run_id}"]
    try:
        _docker("network", "create", *label, run_id)
        _docker(
            "run", "-d", "--name", names["postgres"], "--network", run_id, *label,
            "--memory", f"{limits.postgres_mib}m", "--cpus", str(limits.postgres_cpus),
            "-e", f"POSTGRES_PASSWORD={password}", image_ref("postgres"),
        )  # fmt: skip
        _wait(lambda: _ok("exec", names["postgres"], "pg_isready", "-h", "127.0.0.1"), "postgres")
        for database, schema in (("temporal", "temporal"), ("temporal_visibility", "visibility")):
            _schema(run_id, label, names["postgres"], password, database, schema)
        swap = ["--memory-swap", f"{limits.temporal_swap_mib}m"] if limits.temporal_swap_mib else []
        _docker(
            "run", "-d", "--name", names["temporal"], "--network", run_id, *label,
            "-p", "127.0.0.1::7233",
            "--memory", f"{limits.temporal_mib}m", *swap, "--cpus", str(limits.temporal_cpus),
            "--entrypoint", "temporal-server",
            "--mount", f"type=bind,src={config_dir},dst=/etc/temporal/harness,readonly",
            image_ref("temporalio/server"),
            "--config-file", "/etc/temporal/harness/server.yaml", "start",
            *(a for s in SERVICES for a in ("--service", s)),
        )  # fmt: skip
        address = (
            _docker("port", names["temporal"], "7233/tcp")
            .split()[0]
            .replace("0.0.0.0", "127.0.0.1")
        )
        _register_namespace(address, names["temporal"])
        yield Stack(
            run_id,
            address,
            names["temporal"],
            names["postgres"],
            limits,
            password,
            settings["shards"],
            dynamic,
        )
    finally:
        _remove(run_id)
        shutil.rmtree(config_dir, ignore_errors=True)


def _schema(run_id: str, label: list[str], postgres: str, password: str, db: str, kind: str):
    tool = (
        f"temporal-sql-tool --plugin postgres12 --ep {postgres} -p 5432 -u postgres "
        f"-pw {password} --db {db}"
    )
    _docker(
        "run", "--rm", "--network", run_id, *label, "--entrypoint", "sh",
        image_ref("temporalio/admin-tools"), "-c",
        f"{tool} create-database && {tool} setup-schema -v 0.0 && "
        f"{tool} update-schema -d /etc/temporal/schema/postgresql/v12/{kind}/versioned",
    )  # fmt: skip


def _register_namespace(address: str, container: str) -> None:
    """Registers `NAMESPACE`; the chart creates none. The first calls fail while the services
    join their ring, so the registration is retried until the frontend answers."""
    import asyncio

    from google.protobuf.duration_pb2 import Duration

    async def register() -> None:
        client = await Client.connect(address)
        request = RegisterNamespaceRequest(
            namespace=NAMESPACE, workflow_execution_retention_period=Duration(seconds=RETENTION_S)
        )
        await client.service_client.workflow_service.register_namespace(request)

    last: list[str] = []

    def attempt() -> bool:
        if _docker("inspect", "-f", "{{.State.Running}}", container) != "true":
            tail = _docker("logs", "--tail", "5", container)
            raise StackError(f"temporal exited during startup: {tail[-600:]}")
        try:
            asyncio.run(register())
        except Exception as e:  # noqa: BLE001 - any failure before the server is ready retries
            last[:] = [str(e)[:300]]
            return "already exists" in str(e)
        return True

    _wait(attempt, "temporal frontend", lambda: last[0] if last else "")
    # A namespace is cached by each service after a delay, so a client that starts at once can
    # still be told the namespace is missing.
    time.sleep(3)


def _wait(ready, what: str, why=lambda: "") -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_S
    while not ready():
        if time.monotonic() > deadline:
            raise StackError(f"{what} was not ready after {STARTUP_TIMEOUT_S:.0f} s: {why()}")
        time.sleep(1)


def _ok(*args: str) -> bool:
    return subprocess.run(["docker", *args], capture_output=True, check=False).returncode == 0


def _remove(run_id: str) -> None:
    ids = _docker("ps", "-aq", "--filter", f"label={LABEL}={run_id}").split()
    if ids:
        _docker("rm", "-f", "-v", *ids)
    networks = _docker("network", "ls", "-q", "--filter", f"label={LABEL}={run_id}").split()
    if networks:
        _docker("network", "rm", *networks)


def _docker(*args: str, timeout: float = 300) -> str:
    done = subprocess.run(
        ["docker", *args], capture_output=True, text=True, timeout=timeout, check=False
    )
    if done.returncode != 0:
        raise StackError(f"docker {' '.join(args[:3])}: {done.stderr.strip()[-500:]}")
    return done.stdout.strip()
