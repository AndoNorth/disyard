"""The Temporal client against a dev server, asserting what FakeClient and FakeHandle of
test_temporal.py assume: the workflow of a job is found by its id, its history starts at the first
event, an unknown job raises RPCError and every execution, open or closed, is counted."""

import asyncio
import time
import uuid

import dsy_keys
import pytest
from dsy_acceptance.clients import temporal
from temporalio.api.enums.v1 import EventType
from temporalio.client import Client
from temporalio.service import RPCError

pytestmark = pytest.mark.integration

QUEUE = "acceptance-clients"


@pytest.fixture(scope="module")
def address(t1):
    from dsy_workflow.testing import dev_server

    with dev_server(t1) as address:
        yield address


def new_job() -> str:
    return dsy_keys.job_id("acme", str(uuid.uuid4()))


async def start(client: Client, job: str):
    """Starts a workflow of the job's id that no worker polls, so it stays open."""
    return await client.start_workflow("Unserved", id=dsy_keys.workflow_id(job), task_queue=QUEUE)


def run(address: str, body):
    async def go():
        return await body(await temporal.connect(address))

    return asyncio.run(go())


def test_describe_and_history_read_the_workflow_of_the_job(address):
    job = new_job()

    async def body(client):
        await start(client, job)
        return await temporal.describe(client, job), await temporal.history(client, job)

    described, history = run(address, body)
    assert described.id == dsy_keys.workflow_id(job)
    assert history[0].event_type == EventType.EVENT_TYPE_WORKFLOW_EXECUTION_STARTED


def test_describe_of_an_unknown_job_raises(address):
    with pytest.raises(RPCError):
        run(address, lambda client: temporal.describe(client, new_job()))


def test_executions_counts_open_and_closed_ones_by_workflow_id(address):
    once, twice, never = new_job(), new_job(), new_job()

    async def body(client):
        await start(client, once)
        first = await start(client, twice)
        await first.terminate()
        await start(client, twice)
        deadline = time.monotonic() + 30
        while True:
            found = await temporal.executions(client, [once, twice, never], chunk=2)
            if found == {once: 1, twice: 2} or time.monotonic() > deadline:
                return found
            await asyncio.sleep(0.2)

    assert run(address, body) == {once: 1, twice: 2}
