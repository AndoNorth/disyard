"""A pool worker for the test that kills it: it serves the real `run_task` activity with a simulate
path that runs the fake checkpointing guest and stores its checkpoints as the worker does, and
logs the clock time at which each upload ended.

Usage: python kill_worker.py <temporal address> <queue> <state dir> <store endpoint> <access key>
<secret key>
"""

import asyncio
import json
import sys
import time
from pathlib import Path

from dsy_artifactclient.client import ArtifactClient
from dsy_events.models import ProducerRef
from dsy_keys import attempt_identity
from dsy_runtime.checkpoint_parser import LineParser
from dsy_storecheck.s3 import Creds
from dsy_worker import activity
from dsy_worker.checkpointing import Uploader
from dsy_worker.pools import Context, simulate
from dsy_workflow.testing import connect
from temporalio.worker import Worker

GUEST = "dsy_runtime.testing.checkpointing_guest"
# A checkpoint every 10 s, slower than a first upload on a loaded host, because the fake guest
# rewrites one file name and a lagging worker would read a newer file than its line names.
STEP_S = 1.0
INTERVAL_STEPS = 10
TOTAL_STEPS = 100_000


async def main(address, queue, state, endpoint, access_key, secret_key) -> None:
    state = Path(state)
    store = ArtifactClient(endpoint, Creds(access_key, secret_key))

    async def path(task, context):
        request = task.request
        producer = ProducerRef(
            job=request.jobid,
            task=request.taskid,
            attempt=attempt_identity(task.task_attempt, task.resume_counter),
        )
        ckpt = state / "ckpt"
        ckpt.mkdir()
        uploader = Uploader(
            store, ckpt, producer, request.tenant, task.batch_id, task.seed, "cd" * 32, None
        )
        commit = uploader.commit

        async def logged(line, context):
            ended = await commit(line, context)
            with (state / "uploads.jsonl").open("a") as file:
                file.write(json.dumps({"at": time.time(), "uri": context.checkpoint.uri}) + "\n")
            return ended

        uploader.commit = logged
        argv = [
            sys.executable, "-m", GUEST, "--ckpt", str(ckpt), "--interval", str(INTERVAL_STEPS),
            "--total", str(TOTAL_STEPS), "--step-s", str(STEP_S),
        ]  # fmt: skip
        await simulate._run(argv, ckpt, context, LineParser(), uploader)

    activity.path_of = lambda event: path
    client = await connect(address)
    context = Context(store=store, scratch=state / "scratch", slot_memory_mib=384)
    with activity.serving(context, state / "tmp"):
        async with Worker(
            client,
            task_queue=queue,
            activities=[activity.run_task],
            max_concurrent_activities=1,
            max_heartbeat_throttle_interval=activity.HEARTBEAT_THROTTLE,
        ):
            (state / "ready").touch()
            await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
