"""One worker process of the harness, run on the host outside Docker: `workflow` serves the
workflow and its local activity, `activity` serves the tasks."""

import asyncio
import sys

from temporalio.client import Client
from temporalio.worker import Worker

from . import jobs

ROLES = ("workflow", "activity")


async def serve(role: str, address: str, namespace: str) -> None:
    client = await Client.connect(address, namespace=namespace)
    if role == "workflow":
        worker = Worker(
            client, task_queue=jobs.WORKFLOW_QUEUE, workflows=[jobs.Job], activities=[jobs.place]
        )
    else:
        worker = Worker(
            client,
            task_queue=jobs.ACTIVITY_QUEUE,
            activities=[jobs.work],
            max_concurrent_activities=200,
        )
    await worker.run()


if __name__ == "__main__":
    role, address, namespace = sys.argv[1:4]
    if role not in ROLES:
        raise SystemExit(f"role must be one of {ROLES}, got {role!r}")
    asyncio.run(serve(role, address, namespace))
