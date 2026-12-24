"""The worker stores each checkpoint of a guest before it heartbeats the reference (issue K.2 of
the checkpoint epic): a pointer never names a missing object, a failed upload is its own failure
class, the failure of a task carries the latest reference that was stored, and the heartbeats
report how long the task has gone since it stored one."""

import asyncio
import contextlib
import dataclasses
import hashlib
import json
import signal
import subprocess
import sys
import time
import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from dsy_artifactclient.checkpoint import verify_checkpoint
from dsy_artifactclient.client import ArtifactClient, RetryPolicy
from dsy_artifactclient.errors import ArtifactNotFound, StoreUnavailable
from dsy_artifactclient.keys import attempt_key, uri_of
from dsy_events.models import AttemptReference, ProducerRef
from dsy_runtime.checkpoint_models import CheckpointLine
from dsy_runtime.checkpoint_parser import LineParser, Malformed
from dsy_worker import activity
from dsy_worker.checkpointing import Uploader, UploadFailed
from dsy_worker.metrics import Metrics
from dsy_worker.pools import Context, simulate
from dsy_workflow.models import HeartbeatDetails, TaskInput
from dsy_workflow.testing import connect
from dsy_workflow.testing.pool import RunTaskOnce
from temporalio.testing import ActivityEnvironment
from temporalio.worker import UnsandboxedWorkflowRunner, Worker

VECTOR = Path(__file__).resolve().parents[3] / "contracts/activity/vectors/task-input/valid"
GUEST = "dsy_runtime.testing.checkpointing_guest"
PRODUCER = ProducerRef(job="3f2b8c1e-5a7d-4e90-8b6a-1c2d3e4f5a6b", task="sim-0", attempt="r0a1")
WASM = "cd" * 32
KILL_WORKER = Path(__file__).with_name("kill_worker.py")
# The heartbeat timeout of the pools, contracts/temporal/pools.yaml, and the wait after the upload.
HEARTBEAT_TIMEOUT_S = 60
KILL_AFTER_S = 3
# The fake guest rewrites one file for every checkpoint, so a step slower than a loaded worker's
# read of a line keeps the file the line names from being replaced before it is verified.
STEP_S = 0.3
STARTED = "2026-12-06T10:00:00.000000Z"
AGE = "dsy_worker_checkpoint_age_seconds"


class RecordingStore:
    """Keeps what is put and records every put, in order, in the log it shares with the test."""

    retry = RetryPolicy()

    def __init__(self, log: list, fail_from: int | None = None):
        self.log = log
        self.puts: dict[str, bytes] = {}
        self.fail_from = fail_from

    def head(self, reference):
        if reference.uri.split("/", 3)[3] not in self.puts:
            raise ArtifactNotFound("absent")

    def put_attempt(self, source, kind, name, producer, tenant, batch, seed=None, segment=None,
                    deadline=None, progress=None):  # fmt: skip
        if self.fail_from is not None and len(self.puts) >= self.fail_from:
            raise StoreUnavailable("the store is down")
        body = source.read_bytes() if isinstance(source, Path) else source
        key = attempt_key(kind, name, producer, tenant, batch, seed, segment)
        self.puts[key] = body
        self.log.append(("put", segment, name))
        return AttemptReference(
            uri=uri_of(kind, key),
            sha256=hashlib.sha256(body).hexdigest(),
            size=len(body),
            name=name,
            kind=kind,
            producer=producer,
        )


class Meter:
    """The instruments of a meter, kept as the calls made on them, and each value a gauge is set to
    with the monotonic time it was set."""

    def __init__(self):
        self.calls = []
        self.sets = []

    def create_counter(self, name, **_):
        return type(
            "Counter", (), {"add": lambda _, n, labels=None: self.calls.append((name, n))}
        )()

    def create_histogram_float(self, name, **_):
        return type(
            "Hist", (), {"record": lambda _, v, labels=None: self.calls.append((name, v))}
        )()

    def create_gauge_float(self, name, **_):
        return type(
            "Gauge",
            (),
            {"set": lambda _, v, labels=None: self.sets.append((name, v, time.monotonic()))},
        )()


def uploader(directory, store, metrics=None):
    return Uploader(store, directory, PRODUCER, "acme", "b1", 0, WASM, metrics)


def guest_argv(ckpt, interval, total):
    return [
        sys.executable, "-m", GUEST, "--ckpt", str(ckpt), "--interval", str(interval),
        "--total", str(total), "--step-s", str(STEP_S),
    ]  # fmt: skip


def run_guest(tmp_path, up, context, interval=2, total=6):
    argv = guest_argv(tmp_path, interval, total)
    return asyncio.run(simulate._run(argv, tmp_path, context, LineParser(), up))


def test_each_checkpoint_is_stored_before_the_heartbeat_that_carries_it(tmp_path):
    log = []
    context = Context(store=None, scratch=tmp_path, slot_memory_mib=384)
    context.beat_now = lambda: log.append(("beat", context.checkpoint.uri.split("/")[-2]))
    exit, _, ended = run_guest(tmp_path, uploader(tmp_path, RecordingStore(log)), context)
    assert (exit.code, ended) == (0, None)
    assert log == [
        ("put", "1", "data.bin"), ("put", "1", "checkpoint.json"), ("beat", "1"),
        ("put", "2", "data.bin"), ("put", "2", "checkpoint.json"), ("beat", "2"),
        ("put", "3", "data.bin"), ("put", "3", "checkpoint.json"), ("beat", "3"),
    ]  # fmt: skip


def test_a_store_that_fails_the_write_gives_no_reference_and_ends_the_attempt(tmp_path):
    log = []
    context = Context(store=None, scratch=tmp_path, slot_memory_mib=384)
    context.beat_now = lambda: log.append("beat")
    meter = Meter()
    store = RecordingStore(log, fail_from=2)
    exit, _, ended = run_guest(
        tmp_path, uploader(tmp_path, store, Metrics(meter, "simulate")), context
    )
    assert isinstance(ended, UploadFailed)
    assert ended.classified().cls == "checkpoint_upload_failed"
    assert log == [("put", "1", "data.bin"), ("put", "1", "checkpoint.json"), "beat"]
    assert ("dsy_worker_checkpoint_upload_failures_total", 1) in meter.calls
    uploads = [n for name, n in meter.calls if name == "dsy_worker_checkpoint_upload_seconds"]
    assert len(uploads) == 1 and uploads[0] > 0


def test_a_file_that_is_not_the_line_digest_is_a_malformed_line_and_is_never_stored(tmp_path):
    log = []
    (tmp_path / "checkpoint.bin").write_bytes(b"other")
    up = uploader(tmp_path, RecordingStore(log))
    line = next(
        e.line for e in LineParser().feed(
            ('CHECKPOINT {"format_version":1,"path":"checkpoint.bin","progress":0.5,"sequence":1,'
             '"sha256":"' + "ab" * 32 + '"}\n').encode()
        )
    )  # fmt: skip
    context = Context(store=None, scratch=tmp_path, slot_memory_mib=384)
    ended = asyncio.run(up.commit(line, context))
    assert isinstance(ended, Malformed) and ended.classified().cls == "checkpoint_line_malformed"
    assert log == [] and context.checkpoint is None


def test_the_key_segment_of_a_checkpoint_is_the_sequence_of_its_line_in_decimal(tmp_path):
    """The workflow commits a checkpoint with the sequence it reads from the key segment, so the
    segment is the guest's sequence and not a count of the uploads of this worker."""
    log = []
    body = b"state at the twelfth checkpoint"
    (tmp_path / "checkpoint.bin").write_bytes(body)
    line = CheckpointLine(
        format_version=1,
        path="checkpoint.bin",
        progress=0.5,
        sequence=12,
        sha256=hashlib.sha256(body).hexdigest(),
    )
    context = Context(store=None, scratch=tmp_path, slot_memory_mib=384)
    ended = asyncio.run(uploader(tmp_path, RecordingStore(log)).commit(line, context))
    assert ended is None
    assert log == [("put", "12", "data.bin"), ("put", "12", "checkpoint.json")]
    assert context.checkpoint.uri.split("/")[-2:] == ["12", "checkpoint.json"]


def test_a_failure_after_two_checkpoints_carries_the_second(tmp_path):
    log = []
    context = Context(store=None, scratch=tmp_path, slot_memory_mib=384)
    run_guest(tmp_path, uploader(tmp_path, RecordingStore(log)), context, interval=3, total=6)
    task = TaskInput.model_validate_json((VECTOR / "simulate.json").read_text())
    try:
        raise RuntimeError("the guest broke after its second checkpoint")
    except RuntimeError as error:
        failure = asyncio.run(
            activity._failure(context, task, "guest_failed", "guest_failed: x", STARTED, error)
        )
    details = failure.details[0]
    assert details.checkpoint == context.checkpoint
    assert details.checkpoint.uri.split("/")[-2:] == ["2", "checkpoint.json"]


def test_the_heartbeat_details_carry_the_latest_reference(tmp_path):
    context = Context(store=None, scratch=tmp_path, slot_memory_mib=384)
    run_guest(tmp_path, uploader(tmp_path, RecordingStore([])), context, interval=3, total=6)
    details = activity.heartbeat_details(context, "2026-12-06T10:00:00.000000Z")
    assert details.checkpoint == context.checkpoint is not None


def test_each_stored_checkpoint_restarts_the_age_the_heartbeats_report(monkeypatch, tmp_path):
    """Once the guest stored its first checkpoint, no beat reports an age longer than the longest
    wait between two stored checkpoints, or from the last one to the end of the task."""
    meter = Meter()
    stored = []
    up = uploader(tmp_path, RecordingStore([]))
    commit = up.commit

    async def recorded(line, context):
        ended = await commit(line, context)
        stored.append(time.monotonic())
        return ended

    up.commit = recorded

    async def checkpoints(task, context):
        argv = guest_argv(tmp_path, interval=2, total=10)
        exit, _, ended = await simulate._run(argv, tmp_path, context, LineParser(), up)
        assert (exit.code, ended) == (0, None)
        return object()

    monkeypatch.setattr(simulate, "run", checkpoints)
    task = TaskInput.model_validate_json((VECTOR / "simulate-checkpointed.json").read_text())
    environment = ActivityEnvironment()
    environment.info = dataclasses.replace(
        environment.info, heartbeat_timeout=timedelta(seconds=0.3)
    )
    context = Context(store=None, scratch=tmp_path / "scratch", slot_memory_mib=384)
    with activity.serving(context, tmp_path / "tmp", Metrics(meter, "simulate")):
        asyncio.run(environment.run(activity.run_task, task))
    ended = time.monotonic()
    assert len(stored) == 5
    longest = max(b - a for a, b in zip(stored, [*stored[1:], ended], strict=True))
    ages = [age for name, age, at in meter.sets if name == AGE and at > stored[0]]
    assert ages and max(ages) > 0
    # The worker sets the time inside the commit, a moment before the test records it.
    assert max(ages) <= longest + 0.1


def line_of(path: Path, body: bytes, sequence: int = 1):
    path.write_bytes(body)
    digest = hashlib.sha256(body).hexdigest()
    fields = f'"format_version":1,"path":"{path.name}","progress":0.5,"sequence":{sequence}'
    text = f'CHECKPOINT {{{fields},"sha256":"{digest}"}}\n'
    return next(e.line for e in LineParser().feed(text.encode()))


@pytest.fixture(scope="module")
def real_store(pool_store):
    return ArtifactClient(pool_store.endpoint, pool_store.credentials["simulate"])


@pytest.mark.integration
def test_a_second_write_of_a_key_is_refused_and_is_accepted_only_for_the_same_bytes(
    tmp_path, real_store
):
    """Against SeaweedFS. The batch is new per run, so no key exists before the first write."""
    batch = str(uuid.uuid4())
    context = Context(store=real_store, scratch=tmp_path, slot_memory_mib=384)

    def up():
        return Uploader(real_store, tmp_path, PRODUCER, "acme", batch, 0, WASM, None)

    first = asyncio.run(up().commit(line_of(tmp_path / "c.bin", b"state one"), context))
    stored = context.checkpoint
    assert first is None and stored is not None

    again = asyncio.run(up().commit(line_of(tmp_path / "c.bin", b"state one"), context))
    assert again is None and context.checkpoint == stored

    other = asyncio.run(up().commit(line_of(tmp_path / "c.bin", b"state two"), context))
    assert isinstance(other, UploadFailed)
    assert other.classified().cls == "checkpoint_upload_failed"
    assert context.checkpoint == stored
    assert real_store.get_bytes(stored, 1 << 20) is not None
    [data] = verify_checkpoint(real_store, stored).objects
    assert real_store.get_bytes(data, 1 << 20) == b"state one"


async def _kill_after_two_uploads(address, state, real_store_args, task):
    """Runs a worker process, kills it 3 s after its second upload, and returns the reference of
    the last heartbeat the server holds with the two uploads' times."""
    queue = f"dsy-simulate-{uuid.uuid4()}"
    client = await connect(address)
    process = subprocess.Popen(
        [sys.executable, str(KILL_WORKER), address, queue, str(state), *real_store_args]
    )
    try:
        async with started_workflow(client, queue, task) as handle:
            uploads = state / "uploads.jsonl"
            async with asyncio.timeout(120):
                while not (uploads.exists() and len(uploads.read_text().splitlines()) >= 2):
                    assert process.poll() is None, "the worker process ended early"
                    await asyncio.sleep(0.1)
            await asyncio.sleep(KILL_AFTER_S)
            process.send_signal(signal.SIGKILL)
            process.wait()
            description = await handle.describe()
            pendings = description.raw_description.pending_activities
            assert pendings, f"the activity is not pending: {description.status}"
            [pending] = pendings
            [beat] = client.data_converter.payload_converter.from_payloads(
                pending.heartbeat_details.payloads, [HeartbeatDetails]
            )
            await handle.terminate()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    uploaded = [json.loads(line) for line in uploads.read_text().splitlines()]
    return beat, pending.last_heartbeat_time.ToMilliseconds() / 1000, uploaded[:2]


@contextlib.asynccontextmanager
async def started_workflow(client, queue, task):
    once = f"dsy-run-task-once-{uuid.uuid4()}"
    async with Worker(
        client,
        task_queue=once,
        workflows=[RunTaskOnce],
        workflow_runner=UnsandboxedWorkflowRunner(),
    ):
        yield await client.start_workflow(
            RunTaskOnce.run,
            args=[queue, task, False, HEARTBEAT_TIMEOUT_S, 300],
            id=f"run-task-once-{uuid.uuid4()}",
            task_queue=once,
        )


@pytest.mark.integration
@pytest.mark.pair
def test_a_worker_killed_after_its_second_upload_leaves_the_second_or_the_first_reference(
    temporal, pool_store, tmp_path, capsys
):
    """The lost-work bound of the epic's section 0.3: with the heartbeat timeout of the simulate
    pool, a worker that is SIGKILLed 3 s after its second upload leaves the reference of one of
    the two uploads in the last heartbeat the server holds, and the delay is printed."""
    task = TaskInput.model_validate_json((VECTOR / "simulate.json").read_text())
    creds = pool_store.credentials["simulate"]
    state = tmp_path / "state"
    state.mkdir()
    args = [pool_store.endpoint, creds.access_key, creds.secret_key]
    beat, beat_at, uploaded = asyncio.run(_kill_after_two_uploads(temporal, state, args, task))
    first, second = (u["uri"] for u in uploaded)
    named = [first, second].index(beat.checkpoint.uri) + 1 if beat.checkpoint else None
    with capsys.disabled():
        print(
            f"\nlast heartbeat names upload {named}; "
            f"seconds from upload 1 to that beat {beat_at - uploaded[0]['at']:.1f}, "
            f"from upload 2 {beat_at - uploaded[1]['at']:.1f}"
        )
    assert beat.checkpoint is not None and beat.checkpoint.uri in (first, second)
