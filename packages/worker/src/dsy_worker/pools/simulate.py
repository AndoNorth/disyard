"""The simulate task path: stage the component, warm it up once per pod, run the guest under the
slot's cap and the task's deadline, and collect its results."""

import asyncio
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dsy_artifactclient.errors import ArtifactError
from dsy_artifactclient.staging import collect_outputs, stage_inputs, upload_tail
from dsy_events import format_time
from dsy_events.models import ProducerRef
from dsy_keys import attempt_identity
from dsy_runtime.checkpoint_parser import Checkpoint, LineParser, Malformed
from dsy_runtime.classify import RESULTS, Classified, Facts, classify, read_error_file
from dsy_runtime.command import (
    CKPT,
    INPUT_FILE,
    OUTPUT,
    RESUME,
    CapRefused,
    command,
    warm_up,
)
from dsy_runtime.contract import canonical
from dsy_runtime.run import _marker, copy_input, input_digest, tree_digest, warmed
from dsy_workflow.contract import failure_classes
from dsy_workflow.models import REASON_MAX, FailureDetails, LogTailReference, TaskInput, TaskResult
from temporalio import activity
from temporalio.exceptions import ApplicationError

from .. import read_request
from ..checkpointing import Uploader, UploadFailed
from ..resume import FormatUnreadable, restore
from ..runner import Child, Exit
from . import Context

STUBBED = ()

# What the slot keeps back for the worker itself: its peak while it collects a result at the
# staging cap, plus a quarter, in whole 64 MiB steps (spike S11).
WORKER_RESERVE_MIB = 256
# The end of the task's time that is kept for collecting its outputs and uploading its tail. An
# estimate.
UPLOAD_RESERVE = timedelta(seconds=30)
# The shortest guest timeout, so a task whose time is spent still runs and is classified a timeout.
MIN_TIMEOUT_S = 0.001
# Directories of the scratch root: the task's own, emptied around each task, the warm-up's, and
# the module cache, which lives as long as the pod.
TASK = "task"
WARM_UP = "warm-up"
MODULES = "modules"
# The size of the module cache past which the next warm-up starts from an empty one. A component
# leaves an entry of about 12 MiB, and a pod meets a new component per job that compiled instead of
# hitting the compile cache, so the cache would otherwise outgrow the pod's scratch volume.
MODULES_BUDGET_MIB = 512


async def run(task: TaskInput, context: Context) -> TaskResult:
    info = activity.info()
    started_at = format_time(info.started_time)
    # Temporal starts the start-to-close clock when the activity starts, so time spent waiting in
    # the queue never counts against the guest, unlike the request's deadline.
    deadline = info.started_time + info.start_to_close_timeout - UPLOAD_RESERVE
    request = read_request(task.request)
    producer = ProducerRef(
        job=request.jobid,
        task=request.taskid,
        attempt=attempt_identity(task.task_attempt, task.resume_counter),
    )
    where = (producer, request.tenant, task.batch_id, task.seed)
    work = context.scratch / TASK
    shutil.rmtree(work, ignore_errors=True)
    tail, undeclared, outputs = b"", [], []
    try:
        try:
            staged = await asyncio.to_thread(
                stage_inputs, context.store, request.inputs, work, deadline=_left(deadline)
            )
            [component] = staged.paths.values()
            input_file = staged.directory / INPUT_FILE
            input_file.write_text(canonical(task.params.model_dump(mode="json")))
            memory_mib = context.slot_memory_mib - WORKER_RESERVE_MIB
            uploader = None
            resumed = False
            if task.checkpoint_interval_s is not None:
                uploader = Uploader(
                    context.store,
                    work / CKPT,
                    producer,
                    request.tenant,
                    task.batch_id,
                    task.seed,
                    request.inputs[0]["sha256"],
                    context.metrics,
                )
                if request.resume_checkpoint is not None:
                    await asyncio.to_thread(
                        restore,
                        context.store,
                        request.resume_checkpoint,
                        work / RESUME,
                        context.checkpoint_reads,
                        _left(deadline),
                    )
                    resumed = True
            classified, tail = await _guest(
                component, input_file, work, context, memory_mib, deadline, uploader, resumed
            )
            if classified.cls == "ok":
                collected = await asyncio.to_thread(
                    collect_outputs,
                    context.store,
                    work,
                    request.task_type,
                    *where,
                    deadline=_left(deadline + UPLOAD_RESERVE),
                )
                outputs, undeclared = collected.references, collected.undeclared
        except ArtifactError as error:
            classified = _artifact(error)
        except FormatUnreadable as error:
            classified = error.classified()
        try:
            log_tail = await asyncio.to_thread(
                upload_tail,
                context.store,
                tail,
                *where,
                undeclared=undeclared,
                deadline=_left(deadline + UPLOAD_RESERVE),
            )
            log_tail = LogTailReference.model_validate(log_tail.model_dump())
        except ArtifactError as error:
            if classified.cls == "ok":
                classified = _artifact(error)
            log_tail = None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if classified.cls == "ok":
        return TaskResult(outputs=outputs, log_tail=log_tail, started_at=started_at)
    details = FailureDetails(
        deterministic=classified.deterministic,
        reason=classified.reason[:REASON_MAX],
        started_at=started_at,
        checkpoint=context.checkpoint,
        log_tail=log_tail,
    )
    raise ApplicationError(
        details.reason, details, type=classified.cls, non_retryable=classified.deterministic
    )


async def _guest(
    component: Path,
    input_file: Path,
    work: Path,
    context: Context,
    memory_mib: int,
    deadline: datetime,
    uploader: Uploader | None = None,
    resumed: bool = False,
) -> tuple[Classified, bytes]:
    """Runs the guest once the module cache holds the component, and its class and log tail. With
    an `uploader` the guest checkpoints and each of its checkpoints is stored as it is printed.
    With `resumed` the restored checkpoint is mounted at /resume."""
    checkpoint = uploader is not None
    try:
        # Refused before any warm-up, since no warm-up can make room for the guest.
        command(component, work, memory_mib, None, checkpoint=checkpoint, resume=resumed)
    except CapRefused as refused:
        return classify(None, "", None, Facts(cap_refused=str(refused))), b""
    cache = context.scratch / MODULES
    try:
        if not warmed(component, cache):
            _trim(cache)
            await _warm(component, context.scratch / WARM_UP, cache)
        timeout_s = max(_left(deadline), MIN_TIMEOUT_S)
        digest = copy_input(input_file, work)
        (work / OUTPUT).mkdir(parents=True, exist_ok=True)
        if checkpoint:
            (work / CKPT).mkdir(parents=True, exist_ok=True)
        restored = tree_digest(work / RESUME) if resumed else None
        argv = command(
            component, work, memory_mib, timeout_s, cache, checkpoint=checkpoint, resume=resumed
        )
        exit, tail, ended = await _run(
            argv, work, context, LineParser() if checkpoint else None, uploader
        )
        if ended is not None:
            return ended.classified(), tail
    except OSError as error:
        return classify(None, "", None, Facts(host_error=str(error))), b""
    results = work / OUTPUT / RESULTS["file"]
    facts = Facts(
        oom_event=exit.oom,
        input_modified=input_digest(work) != digest,
        resume_modified=restored is not None and tree_digest(work / RESUME) != restored,
        results_bytes=results.stat().st_size if results.is_file() else None,
    )
    code = -exit.signal if exit.code is None else exit.code
    text = tail.decode(errors="replace")
    return classify(code, text, read_error_file(work), facts), tail


def _trim(cache: Path) -> None:
    """Empties the module cache, its warm markers with it, once it holds more than its budget. A
    marker kept without its entry would send the guest to compile in its own process."""
    held = sum(path.stat().st_size for path in cache.rglob("*") if path.is_file())
    if held > MODULES_BUDGET_MIB * 1024 * 1024:
        shutil.rmtree(cache, ignore_errors=True)


async def _warm(component: Path, scratch: Path, cache: Path) -> None:
    """The warm-up in its own process, recorded as warm only when it succeeds, so a failed one is
    repeated by the next task and this task's guest compiles and reports its own failure."""
    shutil.rmtree(scratch, ignore_errors=True)
    try:
        exit, _, _ = await _run(warm_up(component, scratch, cache), scratch)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    if exit.code == 0:
        marker = _marker(component, cache)
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()


async def _run(
    argv: list[str],
    cwd: Path,
    context: Context | None = None,
    parser: LineParser | None = None,
    uploader: Uploader | None = None,
) -> tuple[Exit, bytes, Malformed | UploadFailed | None]:
    """Runs a child to its end, handing each beat it prints to `context` when given, and stops
    its group if the task ends first, as on a cancel. With a `parser`, a malformed checkpoint
    line stops the child at once and is returned. With an `uploader`, each checkpoint line is
    stored before the next line is read, and a checkpoint that cannot be stored stops the child
    the same way."""
    child = await Child.start(argv, cwd)
    try:
        async for line in child.lines():
            if context is not None:
                context.beat = child.beat
            if parser is None:
                continue
            for event in parser.feed(line.encode() + b"\n"):
                ended = event
                if isinstance(event, Checkpoint) and uploader is not None:
                    ended = await uploader.commit(event.line, context)
                if isinstance(ended, Malformed | UploadFailed):
                    await child.stop()
                    return await child.wait(), child.tail, ended
        return await child.wait(), child.tail, None
    except BaseException:
        await child.stop()
        raise
    finally:
        if context is not None:
            context.beat = None


def _artifact(error: ArtifactError) -> Classified:
    return Classified(error.code, failure_classes()[error.code].deterministic, error.reason)


def _left(deadline: datetime) -> float:
    return (deadline - datetime.now(UTC)).total_seconds()
