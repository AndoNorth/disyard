"""A pool worker process for the test of a SIGTERM: the real drain of the service around a simulate
path that runs the fake checkpointing guest, which never ends by itself.

Usage: python shutdown_worker.py <temporal address> <queue> <state dir> <store endpoint>
<access key> <secret key>
"""

import asyncio
import sys
from pathlib import Path

import fake_guest
from dsy_artifactclient.client import ArtifactClient
from dsy_servicekit.lifecycle import ReadyFile, stopping
from dsy_storecheck.s3 import Creds
from dsy_worker import activity, service
from dsy_worker.pools import Context
from dsy_workflow.testing import connect
from temporalio.worker import Worker

STEP_S = 0.3
INTERVAL_STEPS = 4
TOTAL_STEPS = 1_000_000


async def main(address, queue, state, endpoint, access_key, secret_key) -> None:
    state = Path(state)
    store = ArtifactClient(endpoint, Creds(access_key, secret_key))
    await fake_guest.warm(store, state / "warm")
    given = fake_guest.path(
        state, store, fake_guest.guest_argv(INTERVAL_STEPS, TOTAL_STEPS, STEP_S)
    )
    activity.path_of = lambda event: given
    client = await connect(address)
    context = Context(store=store, scratch=state / "scratch", slot_memory_mib=384)
    ready = ReadyFile(state / "ready")
    ready.arm()
    with stopping() as stop, activity.serving(context, state / "tmp"):
        (state / "tmp").mkdir(parents=True, exist_ok=True)
        worker = Worker(
            client,
            task_queue=queue,
            activities=[activity.run_task],
            max_concurrent_activities=1,
            graceful_shutdown_timeout=service.DRAIN,
            max_heartbeat_throttle_interval=activity.HEARTBEAT_THROTTLE,
        )
        await service._run_until(worker, stop, ready)


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))
