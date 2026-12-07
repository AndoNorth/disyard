"""A task path that runs the fake checkpointing guest through the worker's own run loop, stop
marker and checkpoint uploads, and ends as the simulate path ends: a failure of the class the
end maps to, carrying the latest checkpoint stored. It records the checkpoint lines it stored and
how the run ended in the state directory, for the test that reads them."""

import hashlib
import json
import sys
import uuid
from pathlib import Path

from dsy_events import format_time
from dsy_events.models import ProducerRef
from dsy_keys import attempt_identity
from dsy_runtime.checkpoint_models import CheckpointLine
from dsy_runtime.checkpoint_parser import LineParser
from dsy_worker.checkpointing import Uploader
from dsy_worker.interrupt import STOP_WAIT_S, Stop
from dsy_worker.pools import Context, simulate
from dsy_workflow.models import FailureDetails
from temporalio import activity
from temporalio.exceptions import ApplicationError

GUEST = "dsy_runtime.testing.checkpointing_guest"
WASM = "cd" * 32
LINES = "lines.jsonl"
ENDED = "ended.json"


def guest_argv(interval: int, total: int, step_s: float):
    """The fake guest's command line, for the directory that is /ckpt."""
    return lambda ckpt: [
        sys.executable, "-m", GUEST, "--ckpt", str(ckpt), "--interval", str(interval),
        "--total", str(total), "--step-s", str(step_s),
    ]  # fmt: skip


def path(state: Path, store, argv, wait_s: float = STOP_WAIT_S, segment_s: float | None = None):
    """The task path of a worker whose guest is `argv(ckpt)`."""

    async def run(task, context):
        request = task.request
        producer = ProducerRef(
            job=request.jobid,
            task=request.taskid,
            attempt=attempt_identity(task.task_attempt, task.resume_counter),
        )
        ckpt = state / "ckpt"
        ckpt.mkdir(parents=True, exist_ok=True)
        uploader = Uploader(
            store, ckpt, producer, request.tenant, task.batch_id, task.seed, WASM, None
        )
        commit = uploader.commit

        async def recorded(line, context):
            ended = await commit(line, context)
            with (state / LINES).open("a") as file:
                file.write(json.dumps({"sequence": line.sequence, "progress": line.progress}))
                file.write("\n")
            return ended

        uploader.commit = recorded
        stop = Stop(ckpt, segment_s, wait_s=wait_s)
        exit, _, ended = await simulate._run(
            argv(ckpt), ckpt, context, LineParser(), uploader, stop
        )
        assert ended is not None, f"the guest ended by itself with {exit}"
        assert hasattr(ended, "cause"), f"the run ended on {ended!r}"
        (state / ENDED).write_text(
            json.dumps({"cause": ended.cause, "killed": ended.killed, "exit": exit.code})
        )
        classified = ended.classified()
        details = FailureDetails(
            deterministic=False,
            reason=classified.reason,
            started_at=format_time(activity.info().started_time),
            checkpoint=context.checkpoint,
            log_tail=None,
        )
        raise ApplicationError(details.reason, details, type=classified.cls)

    return run


def stored_lines(state: Path) -> list[dict]:
    return [json.loads(line) for line in (state / LINES).read_text().splitlines()]


async def warm(store, directory: Path) -> None:
    """Uploads one throwaway checkpoint. The first upload of a process takes seconds, which would
    hold the worker's reading of the guest's lines past the replacement of the one file the fake
    guest writes, so a test warms its store before the guest starts."""
    directory.mkdir(parents=True, exist_ok=True)
    body = b"warm"
    (directory / "checkpoint.bin").write_bytes(body)
    line = CheckpointLine(
        format_version=1,
        path="checkpoint.bin",
        progress=0,
        sequence=1,
        sha256=hashlib.sha256(body).hexdigest(),
    )
    producer = ProducerRef(job=str(uuid.uuid4()), task="warm", attempt="r0a1")
    uploader = Uploader(store, directory, producer, "acme", str(uuid.uuid4()), 0, WASM, None)
    context = Context(store=store, scratch=directory, slot_memory_mib=384)
    assert await uploader.commit(line, context) is None
