"""The path of a task on a dev server: the compile cache check before placement, `place` recorded
as a marker and not called on replay, and a failed task that ends the job."""

import asyncio
import hashlib
import json
import time

import pytest
from dsy_stages.recording import type_name
from dsy_temporal import event_data_converter, tracing_interceptor
from dsy_workflow.job import JobWorkflow
from dsy_workflow.testing import Fail, Hang, Succeed, connect
from dsy_workflow.testing.control import FakeControl
from temporalio.api.enums.v1 import EventType
from temporalio.worker import Replayer

pytestmark = pytest.mark.integration

# A job of these tests ends within seconds, so a wedged workflow fails its test.
LIMIT_S = 120
# Long enough for a compile waiting on its pool to look the cache up again more than once.
RECHECKED_S = 30
# The name Temporal's core SDK gives a local activity's marker, which the Python SDK does not
# export; a patch is recorded as a marker of another name.
LOCAL_ACTIVITY_MARKER = "core_local_activity"


def unclaimable(
    control: FakeControl, source_hash: str = "a" * 64, entry: str = "sim"
) -> FakeControl:
    """The control of a key that answers failed to every claim, so its compiles build without a
    claim and look the cache up again while they wait, as they did before the claim."""
    key = hashlib.sha256(f"{source_hash} {entry}".encode()).hexdigest()
    control.failed[key] = time.time() + 3600
    return control


def test_cache_hit_skips(temporal, rig, plan, fan):
    async def body():
        client = await connect(temporal)
        async with rig(client) as this:
            first = await this.start(plan(fan))
            await first.result()
            second = await this.start(plan(fan))
            await second.result()
            return this, first.id, await second.query(JobWorkflow.status)

    this, first_id, status = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    jobs = [t.request.jobid for t in this.pools["compile"].calls]
    # The second job's compile was satisfied by the entry the first job recorded.
    assert len(jobs) == 1 and first_id == f"job-{jobs[0]}"
    [key] = this.control.cache
    [compiled] = this.pools["compile"].calls
    assert compiled.cache_key == key
    states = {t.id: (t.state, t.task_attempt) for t in status.tasks}
    assert states["build"] == ("skipped", 0)
    assert status.job_status == "succeeded"
    second_job = [j for j, _ in this.control.uses]
    assert len(second_job) == 1
    skipped = [
        e for e in this.control.events.values() if e.jobid == second_job[0] and e.taskid == "build"
    ]
    assert [type_name(e.type) for e in skipped] == ["task.skipped"]
    assert skipped[0].data == {"reason": "compile-cache-hit", "cache_key": key}
    # Placement never saw the skipped compile, and its simulate tasks read the cached component.
    component, _ = this.control.cache[key]
    second_sims = [t for t in this.pools["simulate"].calls if t.request.jobid == second_job[0]]
    assert len(second_sims) == 4
    for task in second_sims:
        assert task.request.data["inputs"] == [component.model_dump(mode="json")]
    assert this.control.calls.count("cache_record") == 1


def test_lost_race_compile_takes_the_winners_component(temporal, rig, plan, recording):
    race = {
        "build-a": ("compile", []),
        "build-b": ("compile", []),
        "sim-a": ("simulate", ["build-a"]),
        "sim-b": ("simulate", ["build-b"]),
        "agg": ("aggregate", ["sim-a", "sim-b"]),
    }

    async def body():
        client = await connect(temporal)
        async with rig(
            client, control=unclaimable(recording()), idle=frozenset({"compile"})
        ) as this:
            handle = await this.start(plan(race))
            # Both compiles miss the cache before either builds, as two jobs of one bundle do.
            while this.control.calls.count("cache_claim") < 2:
                await asyncio.sleep(0.05)
            await this.serve("compile")
            return this, await handle.result()

    this, status = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    assert status == "succeeded"
    built = {r.sha256 for c in this.control.commits for r in c.references if r.kind == "component"}
    assert len(built) == 2
    [(winner, _)] = this.control.cache.values()
    assert winner.sha256 in built
    # Each simulate task reads the one recorded component, so the pods warm it once.
    sims = this.pools["simulate"].calls
    assert len(sims) == 2
    for task in sims:
        assert task.request.data["inputs"] == [winner.model_dump(mode="json")]


def test_compiles_queued_behind_their_bundles_build_take_its_entry(temporal, rig, plan, recording):
    """Compiles of one bundle that wait on a one-slot compile pool while the first of them builds
    are withdrawn once its cache entry is recorded, whether the pool took them since or not, so
    the bundle is built once."""
    queued = {
        "build-a": ("compile", []),
        "build-b": ("compile", []),
        "build-c": ("compile", []),
        "sim-a": ("simulate", ["build-a"]),
        "sim-b": ("simulate", ["build-b"]),
        "sim-c": ("simulate", ["build-c"]),
        "agg": ("aggregate", ["sim-a", "sim-b", "sim-c"]),
    }
    taken = []

    def first_builds(task):
        # The pool takes the next compile the moment the first ends, before its entry is recorded,
        # and a build after the first runs until it is cancelled.
        taken.append(task.request.taskid)
        return Succeed() if len(taken) == 1 else Hang()

    async def body():
        client = await connect(temporal)
        async with rig(
            client,
            scripts={"compile": first_builds},
            control=unclaimable(recording()),
            idle=frozenset({"compile"}),
            slots={"compile": 1},
        ) as this:
            handle = await this.start(plan(queued))
            # Every compile misses the cache before any builds, as jobs of one bundle released
            # together do.
            while this.control.calls.count("cache_claim") < 3:
                await asyncio.sleep(0.05)
            await this.serve("compile")
            try:
                ended = await asyncio.wait_for(handle.result(), RECHECKED_S)
            except TimeoutError:
                await handle.terminate("the compiles behind the first build were never withdrawn")
                ended = "waiting on the compiles behind the first build"
            return this, ended, await handle.query(JobWorkflow.status)

    this, ended, status = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    assert ended == "succeeded"
    built = [r for c in this.control.commits for r in c.references if r.kind == "component"]
    [(winner, _)] = this.control.cache.values()
    assert [r.sha256 for r in built] == [winner.sha256]
    [key] = this.control.cache
    states = {t.id: t.state for t in status.tasks if t.id.startswith("build-")}
    skipped = sorted(tid for tid, state in states.items() if state == "skipped")
    assert states[taken[0]] == "succeeded"
    assert skipped == sorted(set(states) - {taken[0]})
    for tid in skipped:
        events = [e for e in this.control.events.values() if e.taskid == tid]
        assert [type_name(e.type) for e in events] == ["task.placed", "task.skipped"]
        assert events[-1].data == {"reason": "compile-cache-hit", "cache_key": key}
    sims = this.pools["simulate"].calls
    assert len(sims) == 3
    for task in sims:
        assert task.request.data["inputs"] == [winner.model_dump(mode="json")]


def test_place_answer_recorded(temporal, rig, plan, fan):
    async def body():
        client = await connect(temporal)
        async with rig(client) as this:
            handle = await this.start(plan(fan))
            await handle.result()
            history = await handle.fetch_history()
        calls = this.placer.calls
        await Replayer(
            workflows=[JobWorkflow],
            data_converter=event_data_converter,
            interceptors=[tracing_interceptor()],
        ).replay_workflow(history)
        return history, calls, this.placer.calls

    history, calls, after_replay = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    markers = [
        e.marker_recorded_event_attributes
        for e in history.events
        if e.event_type == EventType.EVENT_TYPE_MARKER_RECORDED
        and e.marker_recorded_event_attributes.marker_name == LOCAL_ACTIVITY_MARKER
    ]
    placed = [
        m
        for m in markers
        if json.loads(m.details["data"].payloads[0].data).get("activity_type") == "place"
    ]
    assert calls == len(fan) == len(placed)
    for marker in placed:
        [answer] = marker.details["result"].payloads
        assert json.loads(answer.data)["kind"] == "placement"
    # The replay reads every answer from its marker, and the placer is never called again.
    assert after_replay == calls


def test_failed_task_fails_job_and_blocks_its_dependents(temporal, rig, plan, fan):
    async def body():
        client = await connect(temporal)

        def simulate(task):
            return Fail("guest_memory_cap") if task.request.taskid == "sim-b" else Succeed()

        async with rig(client, {"simulate": simulate}) as this:
            handle = await this.start(plan(fan))
            return this, await handle.result(), await handle.query(JobWorkflow.status)

    this, status, query = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    assert status == "failed"
    states = {t.id: (t.state, t.last_class) for t in query.tasks}
    assert states["sim-b"] == ("failed", "guest_memory_cap")
    assert states["sim-a"] == ("succeeded", None)
    assert states["agg"] == ("blocked", None)
    events = [e for e in this.control.events.values() if e.taskid == "sim-b"]
    assert [type_name(e.type) for e in events] == [
        "task.placed",
        "task.started",
        "task.attempt.failed",
        "task.failed",
    ]
    [failed] = [e for e in this.control.events.values() if type_name(e.type) == "job.failed"]
    assert failed.data == {"reason": "retries-exhausted: sim-b"}
    assert this.pools["aggregate"].calls == []
