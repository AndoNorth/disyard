"""The job the harness runs: the shape of spike S3b's workflow, two tasks of 50 ms each.

Each task is preceded by a local activity that names the pool queue, as the product's placement
does, so a row loads Temporal with the same event mix per job: a marker, an activity schedule and
its completion per task. Payloads are CloudEvent-sized JSON of 400 bytes.
"""

import asyncio
import json
from datetime import timedelta

from temporalio import activity, workflow
from temporalio.common import RetryPolicy

WORKFLOW_QUEUE = "harness-workflow"
ACTIVITY_QUEUE = "harness-activity"
TASKS = ("compile", "simulate")
WORK_S = 0.05
EVENT_BYTES = 400
# Two of 100,000 jobs failed on a heartbeat timeout after a lost completion RPC at one CPU
# (spike S3b), so an activity retries instead of failing its job.
ACTIVITY_TIMEOUT = timedelta(seconds=30)
RETRY = RetryPolicy(maximum_attempts=5)


def event(job_id: str, task: str) -> str:
    """A JSON event padded to exactly `EVENT_BYTES` bytes."""
    body = json.dumps({"id": job_id, "task": task, "pad": ""})
    return json.dumps({"id": job_id, "task": task, "pad": "x" * (EVENT_BYTES - len(body))})


@activity.defn
async def place(task: str) -> str:
    return ACTIVITY_QUEUE


@activity.defn
async def work(payload: str) -> str:
    await asyncio.sleep(WORK_S)
    return payload


@workflow.defn
class Job:
    @workflow.run
    async def run(self, job_id: str) -> str:
        for task in TASKS:
            queue = await workflow.execute_local_activity(
                place, task, start_to_close_timeout=timedelta(seconds=5)
            )
            await workflow.execute_activity(
                work,
                event(job_id, task),
                task_queue=queue,
                start_to_close_timeout=ACTIVITY_TIMEOUT,
                retry_policy=RETRY,
            )
        return job_id
