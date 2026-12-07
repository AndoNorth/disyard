"""Fixtures that run JobWorkflow on a dev server with StaticPlacer, FakeControl on the control
queue of the build and a FakePool per pool."""

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import pytest
from dsy_events import Event, build_event
from dsy_events.models import JobParams
from dsy_jobdoc.plan_models import Plan
from dsy_keys import workflow_id
from dsy_temporal import event_data_converter, tracing_interceptor
from dsy_workflow import versioning
from dsy_workflow.contract import naming
from dsy_workflow.models import TaskInput
from dsy_workflow.placement import StaticPlacer
from dsy_workflow.testing import FakeControl, FakePool, Succeed, build_id, connect, control_worker
from dsy_workflow.testing.control import Commit, Emit, Emitted, LoadedPlan
from temporalio import activity
from temporalio.client import Client
from temporalio.runtime import MetricBuffer, Runtime, TelemetryConfig
from temporalio.worker.workflow_sandbox import SandboxedWorkflowRunner, SandboxRestrictions

BUILD_ID = build_id()
# The workflow reads the length of a day from the host's module, so a test that shortens it for the
# pause limit reaches the workflow.
SHORT_DAY = SandboxedWorkflowRunner(
    restrictions=SandboxRestrictions.default.with_passthrough_modules("dsy_workflow.pauselimit")
)

from dsy_workflow.job import JobWorkflow  # noqa: E402
from dsy_workflow.worker import workflow_worker  # noqa: E402

HASH = "a" * 64
SOURCE = {
    "uri": f"s3://dsy-sources/sha256/aa/{HASH}",
    "sha256": HASH,
    "size": 2048,
    "name": "bundle.tar.gz",
    "kind": "source",
}
PARAMS = {
    "compile": {"source": SOURCE, "entry": "sim"},
    "simulate": {"workload": "pi", "args": {"n": 1000}, "seed": 7},
    "aggregate": {"aggregation": "digest_list"},
}
RESOURCES = {
    "compile": {"cpu_milli": 1000, "memory_mib": 1024},
    "simulate": {"cpu_milli": 250, "memory_mib": 384},
    "aggregate": {"cpu_milli": 1000, "memory_mib": 1024},
}
OUTPUT = {"compile": "component", "simulate": "result"}


def _plan(
    tasks: dict[str, tuple[str, list[str]]],
    max_parallel: int = 8,
    *,
    retries: int = 1,
    checkpoint: frozenset[str] = frozenset(),
    allow_partial: frozenset[str] = frozenset(),
    **params,
) -> Plan:
    """A bound plan from `{id: (type, depends_on)}`, whose inputs are the declared output of each
    dependency, with `params` overriding the params of a task type, every task's `retries`, the
    `checkpoint` flag set on the simulate tasks named and `allow_partial` on the aggregate tasks
    named."""
    return Plan.model_validate(
        {
            "plan_version": 1,
            "profile": "ci",
            "max_parallel": max_parallel,
            "parameters": {},
            "tasks": [
                {
                    "id": tid,
                    "type": kind,
                    "pool": kind,
                    "depends_on": sorted(deps),
                    "inputs": [
                        {"task": dep, "output": OUTPUT[tasks[dep][0]]} for dep in sorted(deps)
                    ],
                    **RESOURCES[kind],
                    "run_timeout_s": 600,
                    "retries": retries,
                    "checkpoint": tid in checkpoint,
                    "allow_partial": tid in allow_partial,
                    "params": params.get(kind, PARAMS[kind]),
                }
                for tid, (kind, deps) in tasks.items()
            ],
        }
    )


# A compile, four simulate tasks over it and an aggregate over them.
FAN = {
    "build": ("compile", []),
    "sim-a": ("simulate", ["build"]),
    "sim-b": ("simulate", ["build"]),
    "sim-c": ("simulate", ["build"]),
    "sim-d": ("simulate", ["build"]),
    "agg": ("aggregate", ["sim-a", "sim-b", "sim-c", "sim-d"]),
}


def _accepted(manifest_hash: str | None = None) -> Event:
    """The accepted event of a new job, whose manifest is named by its hash."""
    sha256 = manifest_hash or uuid.uuid4().hex * 2
    return build_event(
        "job.accepted",
        source="/dsy/dispatch",
        tenant="acme",
        jobid=str(uuid.uuid4()),
        priorityclass="standard",
        jobclass="simulate",
        traceparent="00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
        time=datetime(2026, 11, 12, 12, 0, tzinfo=UTC),
        data={
            "manifest": {
                "uri": f"s3://dsy-sources/sha256/{sha256[:2]}/{sha256}",
                "sha256": sha256,
                "size": 2048,
                "name": "manifest.json",
                "kind": "manifest",
            },
            "batch_id": str(uuid.uuid4()),
            "submission_key": f"sub-{uuid.uuid4()}",
        },
    )


PARAMS_BLOCK = JobParams(seed=7, parameters={})


class CountingPlacer(StaticPlacer):
    """StaticPlacer that counts its calls, answers with the activity timeouts of `timeouts` in
    place of pool table v0's, and raises for `down_s` seconds from its first call, as a placement
    service that is down."""

    def __init__(self, timeouts: dict[str, int] | None = None, down_s: float = 0):
        super().__init__()
        self.calls = 0
        self.refused = 0
        self.timeouts = timeouts or {}
        self.down_s = down_s
        self.first: float | None = None

    def place(self, request, escalate=False):
        self.first = self.first or time.monotonic()
        if time.monotonic() - self.first < self.down_s:
            self.refused += 1
            raise RuntimeError("the placement service is down")
        self.calls += 1
        placed = super().place(request, escalate)
        return placed.model_copy(update=self.timeouts) if placed.kind == "placement" else placed


class RecordingControl(FakeControl):
    """FakeControl that keeps every commit in `commits`, where FakeControl keeps the last of each
    task, and every move of the job row in `moves` as `(expected, to, lost)`.

    A move is recorded once per send, keyed by run and activity id, since Temporal runs a local
    activity again under the same id when the workflow task that ran it fails.
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.commits: list[Commit] = []
        self.moves: list[tuple[str, str, str | None]] = []
        self.sends: set[tuple[str | None, str]] = set()

    @activity.defn(name="commit")
    async def commit(self, request: Commit) -> None:
        await FakeControl.commit(self, request)
        self.commits.append(request)

    @activity.defn(name="emit")
    async def emit(self, request: Emit) -> Emitted:
        await self.check(request)
        return self.record(request)

    def record(self, request: Emit) -> Emitted:
        emitted = self.write(request)
        info = activity.info()
        send = (info.workflow_run_id, info.activity_id)
        if (move := request.transition) is not None and send not in self.sends:
            self.sends.add(send)
            self.moves.append((move.expected, move.to, emitted.lost))
        return emitted


class PerJobControl(RecordingControl):
    """RecordingControl whose job rows are one per job, as the database's are, so jobs of one
    test run together and each moves its own row from `admitted`."""

    @activity.defn(name="emit")
    async def emit(self, request: Emit) -> Emitted:
        await self.check(request)
        self.status = self.job_rows.get(request.job_id, "admitted")
        return self.record(request)


@dataclass
class Rig:
    """The workers of one test: the workflow worker, the control worker and the pool fakes."""

    client: Client
    control: FakeControl
    placer: CountingPlacer
    pools: dict[str, FakePool] = field(default_factory=dict)
    # The pools whose worker starts only when the test serves them.
    idle: dict[str, FakePool] = field(default_factory=dict)

    async def start(
        self, plan: Plan, event: Event | None = None, max_history_events: int = 10_000
    ) -> Any:
        """Starts the job of `plan` as admission would, and returns its handle."""
        event = event or _accepted()
        # FakeControl holds one job row, so the row of a job that ended is claimed again for the
        # next one, as admission claims each new row.
        if self.control.status in ("succeeded", "partial", "failed", "cancelled", "terminated"):
            self.control.status = "admitted"
        self.control.plans[event.data["manifest"]["uri"]] = LoadedPlan(
            plan=plan, max_history_events=max_history_events
        )
        return await self.client.start_workflow(
            JobWorkflow.run,
            args=[event, PARAMS_BLOCK],
            id=workflow_id(event.jobid),
            task_queue=naming().workflow.queue,
        )

    async def serve(self, pool: str) -> None:
        """Starts the worker of an idle pool."""
        self.pools[pool] = await self.idle.pop(pool).__aenter__()


Script = Callable[[TaskInput], Any]


def _rig(
    client: Client,
    scripts: dict[str, Script] | None = None,
    control: FakeControl | None = None,
    placer: CountingPlacer | None = None,
    idle: frozenset[str] = frozenset(),
    slots: dict[str, int] | None = None,
):
    """An async context of a Rig whose pools run `scripts`, each succeeding by default, the pools
    of `idle` waiting to be served, the pools of `slots` running that many tasks at once, and
    whose workers carry the tracing interceptor of dsy_temporal."""
    scripts = {pool: lambda task: Succeed() for pool in naming().pools} | (scripts or {})
    this = Rig(client, control or RecordingControl(), placer or CountingPlacer())
    workflow = workflow_worker(
        client,
        BUILD_ID,
        this.placer,
        this.control.emit,
        interceptors=[tracing_interceptor()],
        workflow_runner=SHORT_DAY,
    )
    control_side = control_worker(
        client, this.control, BUILD_ID, interceptors=[tracing_interceptor()]
    )
    pools = {
        pool: FakePool(client, pool, script, slots=(slots or {}).get(pool))
        for pool, script in scripts.items()
    }
    this.pools = {pool: fake for pool, fake in pools.items() if pool not in idle}
    this.idle = {pool: fake for pool, fake in pools.items() if pool in idle}
    return Running(this, [workflow, control_side, *this.pools.values()])


class Running:
    def __init__(self, this: Rig, workers: list):
        self.this = this
        self.workers = workers

    async def __aenter__(self) -> Rig:
        for worker in self.workers:
            await worker.__aenter__()
        await versioning.set_current(self.this.client, BUILD_ID, 60)
        return self.this

    async def __aexit__(self, *exc) -> None:
        served = [p for p in self.this.pools.values() if p not in self.workers]
        for worker in reversed([*self.workers, *served]):
            await worker.__aexit__(*exc)


async def metered(address: str) -> tuple[Client, MetricBuffer]:
    """A client whose runtime buffers every SDK and workflow metric update."""
    await connect(address)
    buffer = MetricBuffer(100_000)
    client = await Client.connect(
        address,
        namespace=naming().namespace,
        data_converter=event_data_converter,
        runtime=Runtime(telemetry=TelemetryConfig(metrics=buffer)),
    )
    return client, buffer


@pytest.fixture
def plan():
    return _plan


@pytest.fixture
def placer():
    return CountingPlacer


@pytest.fixture
def recording():
    return RecordingControl


@pytest.fixture
def per_job():
    return PerJobControl


@pytest.fixture
def meter():
    return metered


@pytest.fixture
def fan() -> dict[str, tuple[str, list[str]]]:
    return dict(FAN)


@pytest.fixture
def accepted():
    return _accepted


@pytest.fixture
def rig():
    return _rig
