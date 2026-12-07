"""The job workflow on a dev server: the ready loop over fan-out and fan-in under max_parallel, the
status query, the events against the stage contract, the workflow metrics and the defect rule of
emit."""

import asyncio
from datetime import UTC, datetime

import pytest
from dsy_events import Event
from dsy_events.models import ATTEMPT_TYPES
from dsy_jobdoc.plan_models import Plan
from dsy_stages import Facts, run_stage_contract
from dsy_stages.facts import SAMPLE_DATA
from dsy_stages.recording import type_name
from dsy_temporal import event_data_converter
from dsy_workflow import pauselimit
from dsy_workflow.contract import naming
from dsy_workflow.job import TIME_FORMAT, Identity, JobWorkflow, start_facts
from dsy_workflow.models import ResumeSignal
from dsy_workflow.testing import Fail, FakeControl, Succeed, Zombie, connect
from temporalio.api.enums.v1 import EventType
from temporalio.client import Client, WorkflowExecutionStatus
from temporalio.runtime import MetricBuffer, Runtime, TelemetryConfig

pytestmark = pytest.mark.integration

# A job of these tests ends within seconds, so a wedged workflow fails its test.
LIMIT_S = 120


def types(control: FakeControl, task: str | None = None) -> list[str]:
    """The event types FakeControl stored, of one task or of the job, in the order written."""
    return [type_name(e.type) for e in control.events.values() if e.taskid == task]


def test_fan_out_fan_in(temporal, rig, plan, fan):
    async def body():
        client = await connect(temporal)
        async with rig(client) as this:
            handle = await this.start(plan(fan))
            return this, await handle.result(), await handle.query(JobWorkflow.status)

    this, status, query = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    assert status == "succeeded"
    pools = this.pools
    assert [t.request.taskid for t in pools["compile"].calls] == ["build"]
    assert sorted(t.request.taskid for t in pools["simulate"].calls) == [
        "sim-a",
        "sim-b",
        "sim-c",
        "sim-d",
    ]
    [aggregate] = pools["aggregate"].calls
    component = this.control.committed[(aggregate.request.jobid, "build")][0]
    for task in pools["simulate"].calls:
        assert task.request.data["inputs"] == [component.model_dump(mode="json")]
        assert task.params.model_dump() == {"workload": "pi", "args": {"n": 1000}, "seed": 7}
    # The aggregate reads the one index that build_index put over the four results.
    [index] = aggregate.request.data["inputs"]
    assert index["kind"] == "index"
    assert this.control.calls.count("build_index") == 1
    assert this.control.calls.index("build_index") < len(this.control.calls) - 1
    assert types(this.control) == ["job.started", "job.succeeded"]
    assert types(this.control, "build") == ["task.placed", "task.started", "task.succeeded"]
    assert types(this.control, "sim-a") == [
        "task.placed",
        "task.started",
        "task.succeeded",
        "task.result.ready",
    ]
    assert this.control.status == "succeeded"
    assert {t.id: t.state for t in query.tasks} == dict.fromkeys(sorted(fan), "succeeded")


def overlap(starts: list[float], seconds: float) -> int:
    """The largest number of runs of `seconds` each that were in flight at once."""
    edges = sorted([(s, 1) for s in starts] + [(s + seconds, -1) for s in starts])
    level = peak = 0
    for _, step in edges:
        level += step
        peak = max(peak, level)
    return peak


def test_max_parallel(temporal, rig, plan):
    seconds = 1.5
    starts: list[float] = []

    def script(task):
        starts.append(asyncio.get_running_loop().time())
        return Zombie(after_s=seconds)

    tasks = {f"sim-{n}": ("simulate", []) for n in range(5)}

    async def body():
        client = await connect(temporal)
        async with rig(client, {"simulate": script}) as this:
            handle = await this.start(plan(tasks, max_parallel=2))
            return await handle.result()

    assert asyncio.run(asyncio.wait_for(body(), LIMIT_S)) == "succeeded"
    assert len(starts) == 5
    # Two at a time, never three: each later start waits for an earlier task to end.
    assert overlap(starts, seconds - 0.2) == 2


def test_status_query(temporal, rig, plan, fan):
    async def body():
        client = await connect(temporal)
        async with rig(client, {"simulate": lambda task: Zombie(after_s=2)}) as this:
            handle = await this.start(plan(fan))
            while not this.pools["simulate"].calls:
                await asyncio.sleep(0.1)
            during = await handle.query(JobWorkflow.status)
            await handle.result()
            return during, await handle.query(JobWorkflow.status)

    during, after = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    assert during.job_status == "running"
    assert during.pause_reason is None
    assert (during.resume_counter, during.control_seq) == (0, 0)
    assert [t.id for t in during.tasks] == sorted(fan)
    states = {t.id: (t.state, t.task_attempt) for t in during.tasks}
    assert states["build"] == ("succeeded", 1)
    assert states["sim-a"] == ("running", 1)
    # A task that never ran shows task attempt 0.
    assert states["agg"] == ("pending", 0)
    assert after.job_status == "succeeded"
    for task in after.tasks:
        assert (task.state, task.task_attempt) == ("succeeded", 1)
        assert (task.guest_left, task.infra_left, task.reschedules) == (1, 10, 0)
        assert (task.last_class, task.checkpoint) == (None, None)


def workflow_stage(emitted: list[Event]):
    """The workflow as a stage: it reads its accepted event as JobWorkflow.run does, and emits the
    events a run wrote, or else the events of `facts.emit` built by its own event builder."""

    def stage(inbound, facts: Facts) -> list[Event]:
        identity = Identity.of(inbound)
        start_facts(inbound)
        if emitted:
            return emitted
        return [
            identity.event(
                name,
                facts.time,
                facts.data.get(name, SAMPLE_DATA[name]),
                **({"taskid": facts.taskid} if name.startswith("task.") else {}),
                **({"attempt": facts.attempt} if name in ATTEMPT_TYPES else {}),
                resume_counter=facts.resume_counter,
                sequence=facts.sequence,
            )
            for name in facts.emit
        ]

    return stage


def test_stage_contract_workflow(temporal, rig, plan, fan, accepted):
    run_stage_contract("workflow", workflow_stage([]))
    event = accepted()

    async def body():
        client = await connect(temporal)
        async with rig(client) as this:
            await (await this.start(plan(fan), event)).result()
            return list(this.control.events.values())

    emitted = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    assert {type_name(e.type) for e in emitted} == {
        "job.started",
        "job.succeeded",
        "task.placed",
        "task.started",
        "task.succeeded",
        "task.result.ready",
    }
    run_stage_contract("workflow", workflow_stage(emitted), [(event, Facts())])


def test_workflow_metrics_recorded(temporal, rig, plan, fan):
    buffer = MetricBuffer(100_000)
    runtime = Runtime(telemetry=TelemetryConfig(metrics=buffer))

    async def client() -> Client:
        await connect(temporal)
        return await Client.connect(
            temporal,
            namespace=naming().namespace,
            data_converter=event_data_converter,
            runtime=runtime,
        )

    async def body():
        async with rig(await client()) as this:
            await (await this.start(plan(fan))).result()
        # A row another stage moved to paused: the start move loses, and the workflow sends it
        # again until the row agrees.
        async with rig(await client(), control=FakeControl(status="paused")) as this:
            handle = await this.start(plan(fan))
            for _ in range(100):
                if any(u.metric.name.endswith("lost_transitions_total") for u in seen):
                    break
                seen.extend(buffer.retrieve_updates())
                await asyncio.sleep(0.1)
            await handle.terminate("the test is over")

    seen: list = []
    asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    seen.extend(buffer.retrieve_updates())
    by_name = {}
    for update in seen:
        by_name.setdefault(update.metric.name, []).append(update)
    history = by_name["dsy_workflow_history_events"]
    assert history and all(u.value > 0 for u in history)
    assert history[0].metric.kind == 2  # histogram
    assert {u.attributes["workflow_type"] for u in history} == {"JobWorkflow"}
    assert sum(u.value for u in by_name["dsy_workflow_lost_transitions_total"]) >= 1
    for name, updates in by_name.items():
        if name.startswith("dsy_"):
            assert not {"job_id", "jobid", "task_id", "taskid"} & set(updates[0].attributes)


def test_emit_defect_fails_the_workflow_task(temporal, rig, plan, fan):
    """A typed error of emit fails the workflow task and not the workflow, which stays open."""

    async def body():
        client = await connect(temporal)
        async with rig(client, control=FakeControl(status=None)) as this:
            handle = await this.start(plan(fan))
            for _ in range(100):
                history = [e.event_type async for e in handle.fetch_history_events()]
                if EventType.EVENT_TYPE_WORKFLOW_TASK_FAILED in history:
                    break
                await asyncio.sleep(0.1)
            description = await handle.describe()
            await handle.terminate("the test is over")
            return history, description.status

    history, status = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    assert EventType.EVENT_TYPE_WORKFLOW_TASK_FAILED in history
    assert status == WorkflowExecutionStatus.RUNNING


# The pause limit of the job workflow, which a dev server tests with a day of a few seconds,
# since its clock cannot be skipped (a time-skipping server has no worker versioning).
DAY = 4
ONE_CHECKPOINTED = {"sim": ("simulate", [])}


def sized(plan, run_timeout_s: int, profile: str = "ci"):
    """`plan` whose checkpointed tasks run for `run_timeout_s` under the limits profile."""
    document = plan.model_dump(mode="json")
    document["profile"] = profile
    for task in document["tasks"]:
        if task["checkpoint"]:
            task["run_timeout_s"] = run_timeout_s
    return Plan.model_validate(document)


def job_times(control) -> dict[str, datetime]:
    """When the job events were written, by event type, the last of a repeated one."""
    return {
        type_name(e.type): datetime.strptime(e.time, TIME_FORMAT).replace(tzinfo=UTC)
        for e in control.events.values()
        if e.taskid is None
    }


def pause_after_checkpoint():
    """The script of a task that hands over one checkpoint at its first attempt and then fails
    with none, and the pause waits that follow it."""
    return lambda task: (
        Fail("timeout", checkpoint=True) if task.task_attempt == 1 else Fail("timeout")
    )


async def paused_job(this, handle, resume_counter: int = 0):
    async with asyncio.timeout(LIMIT_S):
        while True:
            try:
                found = await handle.query(JobWorkflow.status)
            except Exception:  # noqa: BLE001 - a query before the plan loads is refused
                found = None
            if found and (found.job_status, found.resume_counter) == ("paused", resume_counter):
                return found
            await asyncio.sleep(0.1)


def half_limit_updates(buffer: MetricBuffer, seen: list) -> int:
    seen.extend(buffer.retrieve_updates())
    return sum(u.value for u in seen if u.metric.name == "dsy_workflow_pause_half_limit_total")


@pytest.fixture
def day(monkeypatch):
    monkeypatch.setattr(pauselimit, "DAY_S", DAY)
    return DAY


def pause_limit_run(temporal, rig, plan, run_timeout_s: int, profile: str = "ci"):
    """Runs a checkpointed job whose task pauses it and nothing resumes it, and returns the
    failed event's time after the pause, the end reason and the half-limit count."""
    buffer = MetricBuffer(100_000)
    runtime = Runtime(telemetry=TelemetryConfig(metrics=buffer))
    seen: list = []

    async def body():
        await connect(temporal)
        client = await Client.connect(
            temporal,
            namespace=naming().namespace,
            data_converter=event_data_converter,
            runtime=runtime,
        )
        scripts = {"simulate": pause_after_checkpoint()}
        async with rig(client, scripts) as this:
            job = sized(
                plan(ONE_CHECKPOINTED, retries=0, checkpoint=frozenset({"sim"})),
                run_timeout_s,
                profile,
            )
            handle = await this.start(job)
            return this, await handle.result()

    this, status = asyncio.run(asyncio.wait_for(body(), LIMIT_S + 20 * DAY))
    times = job_times(this.control)
    [end] = [e for e in this.control.events.values() if type_name(e.type) == "job.failed"]
    return (
        status,
        end.data["reason"],
        times["job.failed"] - times["job.paused"],
        half_limit_updates(buffer, seen),
    )


def test_pause_limit_of_a_six_hour_job_is_one_day(temporal, rig, plan, day):
    """The limit is the longest run timeout of a checkpointed task, and never under one day: a job
    of 6 hours ends `failed` with `pause-expired` one day after it paused."""
    status, reason, paused_for, halves = pause_limit_run(temporal, rig, plan, day // 4)
    assert (status, reason) == ("failed", "pause-expired")
    assert paused_for.total_seconds() == pytest.approx(1 * day, abs=1)
    assert halves == 1


def test_pause_limit_of_a_twenty_day_job_is_thirteen_days(temporal, rig, plan, day):
    """A job of 20 days, which the permissive profile allows, pauses at most 13 days."""
    status, reason, paused_for, halves = pause_limit_run(
        temporal, rig, plan, 20 * day, "permissive"
    )
    assert (status, reason) == ("failed", "pause-expired")
    assert paused_for.total_seconds() == pytest.approx(13 * day, abs=1)
    assert halves == 1


def test_pause_limit_follows_the_oldest_newest_checkpoint(temporal, rig, plan, day):
    """The checkpoint a task handed over on day 0 is 6 days old when the job pauses again on day 6,
    so the bucket's expiry, and not the limit of 13 days, ends the job 7 days later."""
    buffer = MetricBuffer(100_000)
    runtime = Runtime(telemetry=TelemetryConfig(metrics=buffer))

    async def body():
        await connect(temporal)
        client = await Client.connect(
            temporal,
            namespace=naming().namespace,
            data_converter=event_data_converter,
            runtime=runtime,
        )
        async with rig(client, {"simulate": pause_after_checkpoint()}) as this:
            job = sized(
                plan(ONE_CHECKPOINTED, retries=0, checkpoint=frozenset({"sim"})),
                20 * day,
                "permissive",
            )
            handle = await this.start(job)
            await paused_job(this, handle)
            await asyncio.sleep(6 * day)
            this.control.status = "resume-pending"
            await handle.signal(JobWorkflow.resume, ResumeSignal(control_seq=1, manifest=None))
            await paused_job(this, handle, resume_counter=1)
            return this, await handle.result()

    this, status = asyncio.run(asyncio.wait_for(body(), LIMIT_S + 30 * day))
    times = job_times(this.control)
    [end] = [e for e in this.control.events.values() if type_name(e.type) == "job.failed"]
    assert (status, end.data["reason"]) == ("failed", "pause-expired")
    assert (times["job.failed"] - times["job.paused"]).total_seconds() == pytest.approx(
        7 * day, abs=1
    )


def test_pause_limit_ends_a_job_whose_row_control_moved_to_resume_pending(temporal, rig, plan, day):
    """Control moves the row to `resume-pending` when it accepts a resume, before the signal
    reaches the job: a deadline that fires in between still ends the job `failed`."""

    async def body():
        client = await connect(temporal)
        async with rig(client, {"simulate": pause_after_checkpoint()}) as this:
            handle = await this.start(
                sized(plan(ONE_CHECKPOINTED, retries=0, checkpoint=frozenset({"sim"})), day)
            )
            await paused_job(this, handle)
            this.control.status = "resume-pending"
            return this, await handle.result()

    this, status = asyncio.run(asyncio.wait_for(body(), LIMIT_S + 5 * day))
    [end] = [e for e in this.control.events.values() if type_name(e.type) == "job.failed"]
    assert (status, end.data["reason"]) == ("failed", "pause-expired")
    assert [move[:2] for move in this.control.moves][-1] == ("resume-pending", "failed")


def test_pause_limit_cancelled_by_a_resume_at_half(temporal, rig, plan, day):
    """The counter reads one at half the limit, and a resume then cancels the timer that would end
    the job: the job runs on and succeeds."""
    buffer = MetricBuffer(100_000)
    runtime = Runtime(telemetry=TelemetryConfig(metrics=buffer))
    seen: list = []

    async def body():
        await connect(temporal)
        client = await Client.connect(
            temporal,
            namespace=naming().namespace,
            data_converter=event_data_converter,
            runtime=runtime,
        )
        scripts = {
            "simulate": lambda t: (
                Fail("timeout", checkpoint=True) if t.task_attempt == 1 else Succeed()
            )
        }
        async with rig(client, scripts) as this:
            job = sized(plan(ONE_CHECKPOINTED, retries=0, checkpoint=frozenset({"sim"})), day)
            handle = await this.start(job)
            await paused_job(this, handle)
            async with asyncio.timeout(LIMIT_S):
                while half_limit_updates(buffer, seen) < 1:
                    await asyncio.sleep(0.2)
            this.control.status = "resume-pending"
            await handle.signal(JobWorkflow.resume, ResumeSignal(control_seq=1, manifest=None))
            status = await handle.result()
            await asyncio.sleep(day)
            return status, [e.event_type async for e in handle.fetch_history_events()]

    status, kinds = asyncio.run(asyncio.wait_for(body(), LIMIT_S + 5 * day))
    assert status == "succeeded"
    assert half_limit_updates(buffer, seen) == 1
    started = kinds.count(EventType.EVENT_TYPE_TIMER_STARTED)
    assert (started, kinds.count(EventType.EVENT_TYPE_TIMER_FIRED)) == (2, 1)
    assert kinds.count(EventType.EVENT_TYPE_TIMER_CANCELED) == 1
