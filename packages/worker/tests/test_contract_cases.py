"""The contract cases of each pool are valid task inputs over objects the store holds, and
FakePool, scripted to succeed and to fail as the cases say a pool worker does, passes the activity
contract with them. Runs on a dev server and SeaweedFS."""

import asyncio
import uuid

import pytest
from dsy_artifactclient.client import ArtifactClient
from dsy_artifactclient.keys import split_uri
from dsy_storecheck.s3 import client as s3_client
from dsy_worker.testing import FAILS
from dsy_workflow.contract import check_task_input
from dsy_workflow.testing import (
    Fail,
    FakePool,
    Interruptible,
    Succeed,
    activity_contract,
    connect,
)

pytestmark = [pytest.mark.integration, pytest.mark.pair]


def stored_inputs(task) -> list[str]:
    inputs = [reference["uri"] for reference in task.request.data["inputs"]]
    if task.request.data["task_type"] == "compile":
        inputs.append(task.params.source.uri)
    return inputs


@pytest.mark.parametrize("pool", ["compile", "simulate", "aggregate"])
def test_contract_cases_pass_activity_contract_on_fake_pool(temporal, pool_store, cases, pool):
    given = cases(pool)
    # Only the simulate pool has a guest that checkpoints, so only its cases hold an interrupt.
    assert (given.interrupts is not None) == (pool == "simulate")
    admin = s3_client(pool_store.endpoint, pool_store.credentials["admin"])
    for task in (given.succeeds, given.fails, given.interrupts):
        if task is None:
            continue
        check_task_input(task)
        for uri in stored_inputs(task):
            bucket, key = split_uri(uri)
            admin.head_object(Bucket=bucket, Key=key)
    assert given.succeeds.batch_id == given.fails.batch_id
    assert (given.succeeds.cache_key is not None) == (pool == "compile")

    def script(task):
        if task.task_attempt == given.succeeds.task_attempt:
            return Succeed()
        if given.interrupts is not None and task.task_attempt == given.interrupts.task_attempt:
            return Interruptible()
        return Fail(FAILS[pool])

    async def body():
        client = await connect(temporal)
        store = ArtifactClient(pool_store.endpoint, pool_store.credentials[pool])
        queue = f"dsy-{pool}-{uuid.uuid4()}"
        async with FakePool(client, pool, script, store=store, queue=queue) as fake:
            await activity_contract(client, fake.queue, given)
        return fake.calls

    calls = asyncio.run(body())
    assert [task.task_attempt for task in calls] == ([1, 2, 3] if pool == "simulate" else [1, 2])
