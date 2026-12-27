"""The live platform a scenario reads: the API, Temporal, the object store and the pods, through
forwards held for the block, and the facts a scenario asserts on, read from Temporal's history and
the status query."""

import asyncio
import contextlib
import json
import signal
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field

import dsy_keys
from dsy_clusterkit import INFRA, WORKERS, store_credentials
from dsy_faults.kube import KubeCluster
from dsy_storecheck.s3 import client as s3_client
from dsy_workflow.harness.cluster import TERMINAL, make_deployed_current
from temporalio.api.enums.v1 import PendingActivityState, TimeoutType
from temporalio.service import RPCError

from ...clients import api, observability, postgres, temporal
from ...e2e import CONTEXT, CONTROL_API, DISPATCH, TENANT
from ...fixtures import bundles
from ...smoke import forwarded

CALL_S = 30.0
SIMULATE = "app.kubernetes.io/name=simulate-worker"
SIMULATE_DEPLOYMENT = f"{WORKERS}/simulate-worker"
SIM = "sim"
OBS = "dsy-obs"
RESULTS_BUCKET = "dsy-results"
READ_ROLE = "export"
TEMPORAL_PORT = 7233
# A run stopped from outside gets SIGTERM, as a cancelled run or a stopped background command does,
# or SIGHUP when its terminal closes. Python's default for both ends the process without running a
# finally, so a job the run submitted would go on holding its pool slot.
STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP)


@dataclass(frozen=True)
class Attempt:
    """One run_task activity attempt of a task, as Temporal's history ends it."""

    task: str
    number: int
    resume: int
    worker: str | None
    ended: str

    @property
    def identity(self) -> str:
        return dsy_keys.attempt_identity(self.number, self.resume)

    @property
    def pod(self) -> str | None:
        """The hostname of the worker identity, which is the pod's name."""
        return self.worker.partition("@")[2] if self.worker else None


@dataclass(frozen=True)
class Span:
    """One run_task activity of a task as Temporal's history times it, in Unix seconds: when it was
    scheduled, when a worker started it and when it ended, each None until it happened."""

    task: str
    scheduled: float
    started: float | None
    ended: float | None


@dataclass(frozen=True)
class QueueWait:
    """One scheduling of the simulate task's activity: the schedule-to-start timeout it was given,
    whether a worker started it, and how its wait ended (a timeout type, or None while open)."""

    schedule_to_start_s: float
    started: bool
    ended: str | None


@dataclass
class Job:
    job_id: str
    batch: str
    row: object
    tenant: str


@dataclass
class Surfaces:
    api: api.Api
    loop: asyncio.AbstractEventLoop
    workflows: object
    conn: object
    objects: str
    cluster: KubeCluster
    prometheus: str
    jobs: list[Job] = field(default_factory=list)

    def submit(self, seconds: int, seed: int = 1) -> Job:
        """Submits one job whose simulate task holds `seconds` before it writes its result, over the
        workload library bundle every scenario shares, so only the first compile misses the
        cache."""
        source = self.api.upload_source(bundles.variant("failures-execution"))
        simulate = {
            "workload": "fault",
            "seed": seed,
            "args": {"mode": "slow_start", "seconds": seconds},
        }
        document = api.template(source, simulate)
        key = api.batch_key("failx")
        job_id = self.api.submit_one(document, key)
        row = postgres.job(self.conn, job_id)
        job = Job(job_id, key, row, row.tenant if row else TENANT)
        self.jobs.append(job)
        return job

    def submit_task(self, simulate: dict, memory_mib: int | None = None, seed: int = 1) -> Job:
        """Submits one job whose simulate task runs `simulate`, asking for `memory_mib` when given
        instead of the template's own, and returns it once the API accepted it."""
        source = self.api.upload_source(bundles.variant("failures-execution"))
        document = api.template(source, simulate | {"seed": seed})
        if memory_mib is not None:
            document["tasks"]["sim"]["memory_mib"] = memory_mib
        key = api.batch_key("failx")
        job_id = self.api.submit_one(document, key)
        row = postgres.job(self.conn, job_id)
        job = Job(job_id, key, row, row.tenant if row else TENANT)
        self.jobs.append(job)
        return job

    def sim_waits(self, job: Job) -> list[QueueWait]:
        """Every scheduling of the simulate task's activity in the order Temporal recorded it."""
        try:
            history = self.loop.run_until_complete(temporal.history(self.workflows, job.job_id))
        except RPCError:
            # Admission has not started the workflow yet.
            return []
        scheduled: dict[int, float] = {}
        started: set[int] = set()
        ended: dict[int, str] = {}
        for event in history:
            if event.HasField("activity_task_scheduled_event_attributes"):
                a = event.activity_task_scheduled_event_attributes
                if a.activity_type.name != "run_task":
                    continue
                if json.loads(a.input.payloads[0].data)["request"]["taskid"] == SIM:
                    scheduled[event.event_id] = (
                        a.schedule_to_start_timeout.ToTimedelta().total_seconds()
                    )
            elif event.HasField("activity_task_started_event_attributes"):
                started.add(event.activity_task_started_event_attributes.scheduled_event_id)
            elif event.HasField("activity_task_timed_out_event_attributes"):
                a = event.activity_task_timed_out_event_attributes
                ended[a.scheduled_event_id] = TimeoutType.Name(
                    a.failure.timeout_failure_info.timeout_type
                )
        return [
            QueueWait(timeout, sid in started, ended.get(sid))
            for sid, timeout in sorted(scheduled.items())
        ]

    def submit_many(self, seconds: int, count: int) -> list[Job]:
        """Submits `count` jobs of one template in one batch, in index order, and returns the
        accepted ones in that order."""
        source = self.api.upload_source(bundles.variant("failures-execution"))
        simulate = {
            "workload": "fault",
            "seed": 0,
            "args": {"mode": "slow_start", "seconds": seconds},
        }
        key = api.batch_key("failx")
        lines = api.batch(key, api.template(source, simulate), count)
        answers = api.stream(self.api.url(self.api.dispatch, "batches"), lines, 300.0)
        jobs = []
        for answer in answers:
            if answer.get("outcome") == "accepted":
                row = postgres.job(self.conn, answer["job_id"])
                jobs.append(Job(answer["job_id"], key, row, row.tenant))
        self.jobs.extend(jobs)
        return jobs

    def prom_sum(self, expr: str) -> float:
        """The sum of the series of a PromQL expression, 0 while it has none."""
        return sum(float(i["value"][1]) for i in observability.prom(self.prometheus, expr))

    def place_attempts(self, job: Job) -> list[tuple[str, int]]:
        """Each `place` local activity of the job's history as (task, attempt of its last run): a
        local activity is recorded as a marker once it ends, and its attempt is the number of calls
        the placement service was asked."""
        history = self.loop.run_until_complete(temporal.history(self.workflows, job.job_id))
        found = []
        for event in history:
            if not event.HasField("marker_recorded_event_attributes"):
                continue
            details = event.marker_recorded_event_attributes.details
            if "data" not in details:
                continue
            data = json.loads(details["data"].payloads[0].data)
            if data.get("activity_type") == "place":
                found.append((str(data.get("activity_id")), int(data.get("attempt", 1))))
        return found

    def cancel_all(self) -> None:
        """Cancels every batch this run submitted, so a late job does not hold the pools after the
        scenario."""
        short = api.Api(DISPATCH, CONTROL_API, TENANT, 5.0)
        for job in self.jobs:
            with contextlib.suppress(Exception):
                short.cancel_batch(job.batch, "failures")

    def status(self, job: Job) -> dict:
        return self.api.status(job.job_id)

    def ended(self, job: Job) -> bool:
        return self.status(job)["status"] in TERMINAL

    def tasks(self, job: Job) -> dict[str, dict]:
        """The status query of the job's workflow, each task by id."""
        handle = self.workflows.get_workflow_handle(dsy_keys.workflow_id(job.job_id))
        answer = self.loop.run_until_complete(handle.query("status"))
        if not isinstance(answer, dict):
            answer = json.loads(json.dumps(answer, default=lambda o: o.__dict__))
        return {t["id"]: t for t in answer["tasks"]}

    def running_pod(self, job: Job, task: str = SIM) -> tuple[int, str] | None:
        """The attempt number and the pod of the task's activity that Temporal shows started and
        not ended, or None."""
        try:
            described = self.loop.run_until_complete(temporal.describe(self.workflows, job.job_id))
        except RPCError:
            # Admission has not started the workflow yet.
            return None
        for pending in described.raw_description.pending_activities:
            started = pending.state == PendingActivityState.PENDING_ACTIVITY_STATE_STARTED
            pod = pending.last_worker_identity.partition("@")[2]
            if started and pod.startswith(task_pod_prefix(task)):
                # The activity's own attempt is always 1 (its retry policy has one attempt), so
                # the number of the task's attempt is the workflow's.
                return self.tasks(job)[task]["task_attempt"], pod
        return None

    def attempts(self, job: Job, task: str = SIM) -> list[Attempt]:
        """Every run_task attempt of the task in the order Temporal scheduled it, each with how it
        ended: completed, a timeout type, failed, or open."""
        history = self.loop.run_until_complete(temporal.history(self.workflows, job.job_id))
        scheduled: dict[int, tuple[str, int, int]] = {}
        started: dict[int, str] = {}
        ended: dict[int, str] = {}
        for event in history:
            if event.HasField("activity_task_scheduled_event_attributes"):
                a = event.activity_task_scheduled_event_attributes
                if a.activity_type.name != "run_task":
                    continue
                payload = json.loads(a.input.payloads[0].data)
                request = payload["request"]
                scheduled[event.event_id] = (
                    request["taskid"],
                    payload.get("task_attempt", 0),
                    payload.get("resume_counter", 0),
                )
            elif event.HasField("activity_task_started_event_attributes"):
                a = event.activity_task_started_event_attributes
                started[a.scheduled_event_id] = a.identity
            elif event.HasField("activity_task_completed_event_attributes"):
                ended[event.activity_task_completed_event_attributes.scheduled_event_id] = (
                    "completed"
                )
            elif event.HasField("activity_task_timed_out_event_attributes"):
                a = event.activity_task_timed_out_event_attributes
                ended[a.scheduled_event_id] = (
                    "timed_out:" + TimeoutType.Name(a.failure.timeout_failure_info.timeout_type)
                    if a.failure.timeout_failure_info
                    else "timed_out"
                )
            elif event.HasField("activity_task_failed_event_attributes"):
                a = event.activity_task_failed_event_attributes
                ended[a.scheduled_event_id] = f"failed:{a.failure.application_failure_info.type}"
            elif event.HasField("activity_task_canceled_event_attributes"):
                ended[event.activity_task_canceled_event_attributes.scheduled_event_id] = (
                    "cancelled"
                )
        return [
            Attempt(task_id, number, resume, started.get(sid), ended.get(sid, "open"))
            for sid, (task_id, number, resume) in sorted(scheduled.items())
            if task_id == task
        ]

    def sim_queue_times(self, job: Job) -> tuple[int, int] | None:
        """When Temporal scheduled the simulate task's first activity and when a worker started it,
        in Unix nanoseconds, or None while it has not started."""
        history = self.loop.run_until_complete(temporal.history(self.workflows, job.job_id))
        scheduled = {}
        for event in history:
            if event.HasField("activity_task_scheduled_event_attributes"):
                a = event.activity_task_scheduled_event_attributes
                if a.activity_type.name == "run_task":
                    request = json.loads(a.input.payloads[0].data)["request"]
                    if request["taskid"] == SIM:
                        scheduled.setdefault(event.event_id, event.event_time.ToNanoseconds())
            elif event.HasField("activity_task_started_event_attributes"):
                sid = event.activity_task_started_event_attributes.scheduled_event_id
                if sid in scheduled:
                    return scheduled[sid], event.event_time.ToNanoseconds()
        return None

    def spans(self, job: Job) -> tuple[list[Span], float | None]:
        """Every run_task activity of the job in the order Temporal scheduled it, and when the
        workflow closed, None while it is open."""
        history = self.loop.run_until_complete(temporal.history(self.workflows, job.job_id))
        return spans_of(history)

    def objects_of(self, job: Job, task: str = SIM) -> list[str]:
        """The keys under the job's results for the task, over every attempt."""
        row = job.row
        prefix = f"{row.tenant}/{row.batch_id}/{row.job_id}/{row.seed}/{task}/"
        listed = s3_client(self.objects, store_credentials()[READ_ROLE]).list_objects_v2(
            Bucket=RESULTS_BUCKET, Prefix=prefix
        )
        return [item["Key"] for item in listed.get("Contents", [])]

    def executions(self, job: Job) -> int:
        return self.loop.run_until_complete(temporal.executions(self.workflows, [job.job_id]))[
            job.job_id
        ]

    def events(self, job: Job) -> list:
        return postgres.events(self.conn, job.job_id)

    def pods(self) -> list:
        return self.cluster.pods(SIMULATE)


ACTIVITY_ENDS = (
    "activity_task_completed_event_attributes",
    "activity_task_failed_event_attributes",
    "activity_task_timed_out_event_attributes",
    "activity_task_canceled_event_attributes",
)
WORKFLOW_ENDS = (
    "workflow_execution_completed_event_attributes",
    "workflow_execution_failed_event_attributes",
    "workflow_execution_canceled_event_attributes",
    "workflow_execution_terminated_event_attributes",
    "workflow_execution_timed_out_event_attributes",
)


def spans_of(history: list) -> tuple[list[Span], float | None]:
    """The run_task activities of a workflow history with their times, and the workflow's close
    time. Temporal writes the started event of an activity when the activity ends, stamped with the
    time the worker started it, so a started time reads only once the activity ended."""
    found: dict[int, list] = {}
    closed = None
    for event in history:
        at = event.event_time.ToNanoseconds() / 1e9
        if event.HasField("activity_task_scheduled_event_attributes"):
            a = event.activity_task_scheduled_event_attributes
            if a.activity_type.name == "run_task":
                task = json.loads(a.input.payloads[0].data)["request"]["taskid"]
                found[event.event_id] = [task, at, None, None]
        elif event.HasField("activity_task_started_event_attributes"):
            sid = event.activity_task_started_event_attributes.scheduled_event_id
            if sid in found:
                found[sid][2] = at
        elif any(event.HasField(name) for name in WORKFLOW_ENDS):
            closed = at
        else:
            ending = next((name for name in ACTIVITY_ENDS if event.HasField(name)), None)
            if ending and (sid := getattr(event, ending).scheduled_event_id) in found:
                found[sid][3] = at
    return [Span(*found[sid]) for sid in sorted(found)], closed


def task_pod_prefix(task: str) -> str:
    """The pool's worker a task type runs on: the simulate task `sim` runs on simulate-worker."""
    return {"build": "compile-worker", "agg": "aggregate-worker"}.get(task, "simulate-worker")


@contextlib.contextmanager
def interruptible() -> Iterator[None]:
    """For the block, a stop signal raises KeyboardInterrupt as SIGINT does, so the cleanup of the
    block runs and pytest ends the session. A stop after the first is ignored, so the cleanup the
    first started can finish. A signal the process ignores, as under nohup, stays ignored. Only the
    main thread can set a handler, so in another thread the block runs as it would without this."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    # getsignal answers None for a handler set outside Python, which could not be put back.
    previous = {
        stop: handler
        for stop in STOP_SIGNALS
        if (handler := signal.getsignal(stop)) not in (signal.SIG_IGN, None)
    }

    def stopped(number: int, _frame: object) -> None:
        for stop in previous:
            signal.signal(stop, signal.SIG_IGN)
        raise KeyboardInterrupt(f"stopped by {signal.Signals(number).name}")

    for stop in previous:
        signal.signal(stop, stopped)
    try:
        yield
    finally:
        for stop, handler in previous.items():
            signal.signal(stop, handler)


@contextlib.contextmanager
def live() -> Iterator[Surfaces]:
    """The platform behind forwards held for the block, and one event loop for Temporal. Every
    batch the block submitted is cancelled when it ends, by an error, an interrupt or a stop
    signal."""
    loop = asyncio.new_event_loop()
    client = api.Api(DISPATCH, CONTROL_API, TENANT, CALL_S)
    with interruptible(), contextlib.ExitStack() as stack:
        database = stack.enter_context(forwarded(INFRA, "pod/appdb-0", 5432))
        objects = stack.enter_context(forwarded(INFRA, "svc/objectstore", 8333))
        server = stack.enter_context(forwarded(INFRA, "svc/temporal-frontend", TEMPORAL_PORT))
        metrics = stack.enter_context(forwarded(OBS, "svc/prometheus", 9090))
        conn = stack.enter_context(postgres.connect(database))
        workflows = loop.run_until_complete(temporal.connect(server))
        # A first deploy has no current build, and a job then goes to no worker.
        loop.run_until_complete(make_deployed_current(workflows, CONTEXT))
        surfaces = Surfaces(
            client, loop, workflows, conn, f"http://{objects}", KubeCluster(), f"http://{metrics}"
        )
        try:
            yield surfaces
        finally:
            surfaces.cancel_all()
            loop.close()
