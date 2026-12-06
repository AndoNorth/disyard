"""A SIGTERM to the worker process (issue K.4 of the checkpoint epic): the task in flight ends as
worker_shutdown inside the grace of the pod with the final checkpoint of its guest. The worker is
its own process, with the service's drain around the fake checkpointing guest."""

import asyncio
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import fake_guest  # noqa: E402
from dsy_artifactclient.checkpoint import verify_checkpoint  # noqa: E402
from dsy_artifactclient.client import ArtifactClient  # noqa: E402
from dsy_worker.interrupt import DRAIN_S, GRACE_S  # noqa: E402
from dsy_workflow.contract import check_failure  # noqa: E402
from dsy_workflow.models import RaisedFailure, TaskInput  # noqa: E402
from dsy_workflow.testing import connect  # noqa: E402
from dsy_workflow.testing.pool import RunTaskOnce  # noqa: E402
from temporalio.worker import UnsandboxedWorkflowRunner, Worker  # noqa: E402

pytestmark = [pytest.mark.integration, pytest.mark.pair]

VECTOR = Path(__file__).resolve().parents[3] / "contracts/activity/vectors/task-input/valid"
WORKER = Path(__file__).with_name("shutdown_worker.py")
HEARTBEAT_TIMEOUT_S = 60


def test_a_sigterm_ends_the_attempt_as_worker_shutdown_inside_the_grace_with_a_final_checkpoint(
    temporal, pool_store, tmp_path
):
    credentials = pool_store.credentials["simulate"]
    store = ArtifactClient(pool_store.endpoint, credentials)
    task = TaskInput.model_validate_json((VECTOR / "simulate-checkpointed.json").read_text())
    task = task.model_copy(update={"batch_id": str(uuid.uuid4())})
    state = tmp_path / "state"
    state.mkdir()
    queue = f"dsy-simulate-{uuid.uuid4()}"
    process = subprocess.Popen(
        [
            sys.executable,
            str(WORKER),
            temporal,
            queue,
            str(state),
            pool_store.endpoint,
            credentials.access_key,
            credentials.secret_key,
        ]  # fmt: skip
    )

    async def body():
        client = await connect(temporal)
        once = f"dsy-run-task-once-{uuid.uuid4()}"
        async with Worker(
            client,
            task_queue=once,
            workflows=[RunTaskOnce],
            workflow_runner=UnsandboxedWorkflowRunner(),
        ):
            handle = await client.start_workflow(
                RunTaskOnce.run,
                args=[queue, task, False, HEARTBEAT_TIMEOUT_S, 600],
                id=f"run-task-once-{uuid.uuid4()}",
                task_queue=once,
            )
            lines = state / fake_guest.LINES
            async with asyncio.timeout(120):
                while not (lines.exists() and lines.read_text()):
                    assert process.poll() is None, "the worker process ended early"
                    await asyncio.sleep(0.1)
            signalled = time.monotonic()
            process.send_signal(signal.SIGTERM)
            outcome = await handle.result()
            return outcome, time.monotonic() - signalled

    try:
        outcome, took = asyncio.run(asyncio.wait_for(body(), 240))
        assert process.wait(30) == 0
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    print(f"worker_shutdown {took:.1f} s after the SIGTERM, grace {GRACE_S} s")
    failure = RaisedFailure.model_validate(
        {"type": outcome["type"], "details": outcome["details"][0]}
    )
    check_failure(failure)
    assert failure.type == "worker_shutdown"
    assert DRAIN_S <= took < GRACE_S
    last = fake_guest.stored_lines(state)[-1]
    assert verify_checkpoint(store, failure.details.checkpoint).progress == last["progress"]
