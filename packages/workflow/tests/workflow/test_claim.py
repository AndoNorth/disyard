"""The claim on a compile's cache key: jobs of one bundle build it once, whichever pool serves them,
and a claim is freed whenever its holder cannot finish the build.

Each test runs on a dev server with FakeControl, whose claims follow the table `compile_claim` of
the state contract, and compile pools of one or two slots.
"""

import asyncio
import time

import pytest
from dsy_stages.recording import type_name
from dsy_workflow.job import JobWorkflow
from dsy_workflow.models import ControlSignal
from dsy_workflow.testing import Fail, Hang, Succeed, connect
from temporalio.client import WorkflowExecutionStatus

pytestmark = pytest.mark.integration

LIMIT_S = 180
# A job that waits on a held key asks again after 10 s, so a test that needs one ask waits that
# long.
ASKED_S = 60
# The lease of a compile claim: the compile pool's schedule-to-start of 1800 s, the plan's run
# timeout of 600 s and the pool's start-to-close margin of 120 s, from
# contracts/temporal/pools.yaml.
LEASE_S = 1800 + 600 + 120


def signal(seq: int) -> ControlSignal:
    return ControlSignal(control_seq=seq, reason="sent by the test")


CHAIN = {
    "build": ("compile", []),
    "sim": ("simulate", ["build"]),
    "agg": ("aggregate", ["sim"]),
}
JOBS = 4


async def claimed(this, count: int) -> None:
    """Waits until `count` compiles asked for their key, as jobs of one bundle released together
    do."""
    # A build without the claim looks the cache up where this one claims.
    while (
        this.control.calls.count("cache_claim") + this.control.calls.count("cache_lookup") < count
    ):
        await asyncio.sleep(0.05)


def builds(this) -> list[str]:
    return [t.request.jobid for t in this.pools["compile"].calls]


@pytest.mark.parametrize("slots", [1, 2])
def test_jobs_of_one_bundle_build_it_once(temporal, rig, plan, per_job, slots):
    """The first compile to ask claims the key and every other, of any job, waits for its entry
    instead of joining the pool queue, so a one-slot pool and a two-slot pool each build once.
    Without the claim a one-slot pool builds the bundle again as it takes the next compile before
    the first one's entry is recorded."""

    async def body():
        client = await connect(temporal)
        async with rig(
            client, control=per_job(), idle=frozenset({"compile"}), slots={"compile": slots}
        ) as this:
            handles = [await this.start(plan(CHAIN)) for _ in range(JOBS)]
            await claimed(this, JOBS)
            await this.serve("compile")
            ended = [await asyncio.wait_for(h.result(), ASKED_S) for h in handles]
            return this, handles, ended

    this, handles, ended = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    assert ended == ["succeeded"] * JOBS
    assert len(builds(this)) == 1
    [key] = this.control.cache
    waiters = {h.id.removeprefix("job-") for h in handles} - set(builds(this))
    assert len(waiters) == JOBS - 1
    skipped = [
        e
        for e in this.control.events.values()
        if type_name(e.type) == "task.skipped" and e.taskid == "build"
    ]
    assert sorted(e.jobid for e in skipped) == sorted(waiters)
    assert {e.data["reason"] for e in skipped} == {"compile-cache-hit"}
    # A waiter is never placed, so it never joined the pool queue.
    placed = {
        e.jobid
        for e in this.control.events.values()
        if type_name(e.type) == "task.placed" and e.taskid == "build"
    }
    assert placed == set(builds(this))
    for job in waiters:
        assert not any(
            e.jobid == job and e.taskid == "build" and type_name(e.type) == "task.placed"
            for e in this.control.events.values()
        )
    assert key in this.control.cache and this.control.claims == {}


def test_a_claim_lasts_one_attempt(temporal, rig, plan):
    async def body():
        client = await connect(temporal)
        async with rig(client) as this:
            handle = await this.start(plan(CHAIN))
            await handle.result()
            return this

    this = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    [request] = this.control.claim_requests
    assert (request.task, request.lease_s) == ("build", LEASE_S)


def test_a_holder_that_exhausts_its_retries_hands_the_claim_to_the_next_compile(
    temporal, rig, plan, per_job
):
    """A failure that is not deterministic leaves no failure window, so the waiting compile takes
    the claim and builds."""
    taken = []

    def build(task):
        taken.append(task.request.jobid)
        return Fail("compile_timeout") if len(taken) == 1 else Succeed()

    async def body():
        client = await connect(temporal)
        async with rig(client, {"compile": build}, per_job(), idle=frozenset({"compile"})) as this:
            first = await this.start(plan(CHAIN, retries=0))
            await claimed(this, 1)
            second = await this.start(plan(CHAIN, retries=0))
            await claimed(this, 2)
            await this.serve("compile")
            return this, await first.result(), await asyncio.wait_for(second.result(), ASKED_S)

    this, first, second = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    assert (first, second) == ("failed", "succeeded")
    assert len(taken) == 2 and taken[0] != taken[1]
    assert this.control.failed == {}
    assert this.control.calls.count("cache_release") == 1


def test_a_deterministic_failure_lets_the_waiting_compile_build_on_its_own(
    temporal, rig, plan, per_job
):
    """The failed key answers `failed`, so the other job builds without a claim, as it did before
    the claim, and the bundle's failure is not hidden behind a wait."""
    taken = []

    def build(task):
        taken.append(task.request.jobid)
        return Fail("compile_failed") if len(taken) == 1 else Succeed()

    async def body():
        client = await connect(temporal)
        async with rig(client, {"compile": build}, per_job(), idle=frozenset({"compile"})) as this:
            first = await this.start(plan(CHAIN))
            await claimed(this, 1)
            second = await this.start(plan(CHAIN))
            await claimed(this, 2)
            await this.serve("compile")
            return this, await first.result(), await asyncio.wait_for(second.result(), ASKED_S)

    this, first, second = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    assert (first, second) == ("failed", "succeeded")
    assert len(taken) == 2
    [key] = this.control.cache
    # The failed mark is what let the second compile build without a claim, and it lasts the
    # lease, which a grant of the key would have cleared.
    assert LEASE_S - ASKED_S <= this.control.failed[key] - time.time() <= LEASE_S
    assert this.control.calls.count("cache_release") == 1
    assert this.control.claims == {}
    assert this.control.calls.count("cache_record") == 1


def test_a_manual_pause_frees_the_claim_of_a_compile_that_never_started(
    temporal, rig, plan, per_job, placer
):
    """The holder's compile waits on an idle pool, the pause withdraws it when its schedule-to-start
    ends, and the claim goes to the other job's compile."""

    async def body():
        client = await connect(temporal)
        short = placer({"schedule_to_start_s": 2})
        async with rig(
            client, control=per_job(), placer=short, idle=frozenset({"compile"})
        ) as this:
            holder = await this.start(plan(CHAIN))
            await claimed(this, 1)
            other = await this.start(plan(CHAIN))
            await claimed(this, 2)
            await holder.signal(JobWorkflow.pause, signal(1))
            while this.control.calls.count("cache_release") < 1:
                await asyncio.sleep(0.1)
            await this.serve("compile")
            ended = await asyncio.wait_for(other.result(), ASKED_S)
            await holder.signal(JobWorkflow.cancel, signal(2))
            return this, holder, ended, await holder.result()

    this, holder, ended, cancelled = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    assert (ended, cancelled) == ("succeeded", "cancelled")
    assert builds(this) and holder.id.removeprefix("job-") not in builds(this)
    assert len(builds(this)) == 1


def test_a_terminated_holder_frees_the_claim_without_releasing_it(temporal, rig, plan, per_job):
    """A terminate cancels the holder's path, so it releases nothing, and the claim is free
    because the holder's job row is terminal."""

    async def body():
        client = await connect(temporal)
        taken = []

        def build(task):
            taken.append(task.request.jobid)
            return Hang() if len(taken) == 1 else Succeed()

        async with rig(client, {"compile": build}, per_job()) as this:
            holder = await this.start(plan(CHAIN))
            while not this.pools["compile"].calls:
                await asyncio.sleep(0.05)
            other = await this.start(plan(CHAIN))
            await claimed(this, 2)
            await holder.signal(JobWorkflow.terminate, signal(1))
            ended = await asyncio.wait_for(other.result(), ASKED_S)
            return this, ended, await holder.result()

    this, ended, held = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    assert (ended, held) == ("succeeded", "terminated")
    assert this.control.calls.count("cache_release") == 0
    assert len(builds(this)) == 2


def test_a_control_request_ends_the_wait_on_a_held_key(temporal, rig, plan, per_job):
    """A job waiting on a held key is cancelled at once, not at its next ask."""

    async def body():
        client = await connect(temporal)
        async with rig(client, {"compile": lambda task: Hang()}, per_job()) as this:
            holder = await this.start(plan(CHAIN))
            while not this.pools["compile"].calls:
                await asyncio.sleep(0.05)
            waiter = await this.start(plan(CHAIN))
            await claimed(this, 2)
            await waiter.signal(JobWorkflow.cancel, signal(1))
            ended = await asyncio.wait_for(waiter.result(), 5)
            await holder.terminate("done")
            return ended, (await holder.describe()).status

    ended, held = asyncio.run(asyncio.wait_for(body(), LIMIT_S))
    assert ended == "cancelled"
    assert held == WorkflowExecutionStatus.TERMINATED
