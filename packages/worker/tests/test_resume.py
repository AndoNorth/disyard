"""A task that carries `resume_checkpoint` restores it at /resume before the guest starts (issue K.3
of the checkpoint epic): a damaged object is CHECKPOINT_CORRUPT and a format the module does not
read is checkpoint_format_unreadable, each with the guest never started, and a resumed run ends
with the digest of a straight one."""

import asyncio
import dataclasses
import hashlib
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from dsy_artifactclient.checkpoint import write_checkpoint
from dsy_artifactclient.client import FileSink, MemorySink, RetryPolicy
from dsy_artifactclient.errors import ArtifactCorrupt, ArtifactLost, ArtifactNotFound
from dsy_artifactclient.keys import attempt_key, content_key, split_uri, uri_of
from dsy_events.models import AttemptReference, ContentReference, ProducerRef
from dsy_runtime.checkpoint_parser import LineParser
from dsy_runtime.command import RESUME
from dsy_runtime.testing import checkpointing_guest as fake
from dsy_worker.pools import Context, simulate
from dsy_worker.resume import restore
from dsy_workflow.models import TaskInput
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"
VECTOR = CONTRACTS / "activity/vectors/task-input/valid/simulate-checkpointed.json"
BUILD_INFOS = CONTRACTS / "workload/vectors/build-info/valid"
GUEST = "dsy_runtime.testing.checkpointing_guest"
PRODUCER = ProducerRef(job="3f2b8c1e-5a7d-4e90-8b6a-1c2d3e4f5a6b", task="sim-0", attempt="r0a1")
WASM = "cd" * 32
TOTAL = 6
READS = [1, 2]


class MemoryStore:
    """The objects of a store in a dict. A read gives the object or fails as the client's read
    does once its second fetch fails too."""

    retry = RetryPolicy()

    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put_attempt(self, source, kind, name, producer, tenant, batch, seed=None, segment=None,
                    deadline=None, progress=None):  # fmt: skip
        body = source.read_bytes() if isinstance(source, Path) else source
        key = attempt_key(kind, name, producer, tenant, batch, seed, segment)
        self.objects[key] = body
        return AttemptReference(
            uri=uri_of(kind, key),
            sha256=hashlib.sha256(body).hexdigest(),
            size=len(body),
            name=name,
            kind=kind,
            producer=producer,
        )

    def _read(self, reference, sink, deadline, progress):
        key = split_uri(reference.uri)[1]
        body = self.objects.get(key)
        if body is None:
            fault = ArtifactNotFound(reference.uri)
        elif hashlib.sha256(body).hexdigest() != reference.sha256:
            fault = ArtifactCorrupt(f"{reference.uri} has another SHA-256")
        else:
            sink.begin()
            sink.write(body)
            sink.finish()
            return
        raise ArtifactLost(f"{reference.uri}: {fault.code}", fault)

    def get(self, reference, dest, *, deadline=None, progress=None):
        self._read(reference, FileSink(Path(dest)), deadline, progress)

    def get_bytes(self, reference, max_bytes, *, deadline=None, progress=None):
        sink = MemorySink()
        self._read(reference, sink, deadline, progress)
        return bytes(sink.buffer)


def stored_checkpoint(store, step, format_version=1, path=fake.OBJECT):
    """The checkpoint a guest of `TOTAL` steps leaves at `step`, written as the worker writes it."""
    data = json.dumps({"step": step}, sort_keys=True).encode()
    meta = {
        "format_version": format_version,
        "progress": step / TOTAL,
        "wasm_sha256": WASM,
        "path": path,
    }
    reference = write_checkpoint(store, data, PRODUCER, "acme", "b1", 0, "1", meta)
    return reference, data


def task_resuming(reference, build_info=None) -> TaskInput:
    task = json.loads(VECTOR.read_text())
    task["request"]["data"]["resume_checkpoint"] = reference.model_dump(mode="json")
    if build_info is not None:
        task["build_info"] = build_info.model_dump(mode="json")
    return TaskInput.model_validate(task)


def stored_build_info(store, vector: str) -> ContentReference:
    """The build-info vector `vector` of the workload contract, stored as a compile stores it."""
    body = (BUILD_INFOS / vector).read_bytes()
    sha256 = hashlib.sha256(body).hexdigest()
    key = content_key("build-info", sha256)
    store.objects[key] = body
    return ContentReference(
        uri=uri_of("build-info", key),
        sha256=sha256,
        size=len(body),
        name="build-info.json",
        kind="build-info",
    )


@pytest.fixture
def guest_log(monkeypatch, tmp_path):
    """Replaces what runs after the restore with a record of its start, so a test sees what the
    guest would have met and whether it started at all."""
    started = []

    async def _guest(component, input_file, work, context, memory_mib, deadline, uploader=None,
                     resumed=False, segment_s=None):  # fmt: skip
        file = work / RESUME / fake.OBJECT
        started.append((resumed, file.read_bytes() if file.exists() else None))
        return simulate.Classified("ok", False, ""), b""

    def stage(client, inputs, work, deadline=None, progress=None):
        directory = work / "input"
        directory.mkdir(parents=True)
        wasm = directory / "component.wasm"
        wasm.write_bytes(b"\0asm")
        return type("Staged", (), {"directory": directory, "paths": {"component.wasm": wasm}})()

    def reference(kind, name):
        return AttemptReference(
            uri=uri_of(kind, name), sha256="0" * 64, size=1, name=name, kind=kind, producer=PRODUCER
        )

    def collected(*args, **kwargs):
        return type("Collected", (), {"references": [reference("result", "r")], "undeclared": []})()

    tail = reference("log-tail", "t")
    monkeypatch.setattr(simulate, "_guest", _guest)
    monkeypatch.setattr(simulate, "stage_inputs", stage)
    monkeypatch.setattr(simulate, "collect_outputs", collected)
    monkeypatch.setattr(simulate, "upload_tail", lambda *a, **k: tail)
    return started


def run_task(task, store, scratch, reads=READS):
    environment = ActivityEnvironment()
    environment.info = dataclasses.replace(
        environment.info,
        started_time=datetime.now(UTC),
        start_to_close_timeout=timedelta(seconds=300),
    )
    context = Context(store=store, scratch=scratch, slot_memory_mib=512, checkpoint_reads=reads)
    return asyncio.run(environment.run(simulate.run, task, context))


def test_the_guest_starts_with_the_stored_bytes_at_resume(tmp_path, guest_log):
    store = MemoryStore()
    reference, data = stored_checkpoint(store, step=4)
    run_task(task_resuming(reference), store, tmp_path)
    assert guest_log == [(True, data)]


def test_a_task_without_a_resume_checkpoint_starts_with_no_resume(tmp_path, guest_log):
    task = json.loads(VECTOR.read_text())
    task["request"]["data"].pop("resume_checkpoint", None)
    run_task(TaskInput.model_validate(task), MemoryStore(), tmp_path)
    assert guest_log == [(False, None)]


def test_a_tampered_object_is_checkpoint_corrupt_and_the_guest_never_starts(tmp_path, guest_log):
    store = MemoryStore()
    reference, _ = stored_checkpoint(store, step=4)
    [data_key] = [key for key in store.objects if key.endswith("/data.bin")]
    store.objects[data_key] = b"x" + store.objects[data_key][1:]
    with pytest.raises(ApplicationError) as failed:
        run_task(task_resuming(reference), store, tmp_path)
    assert failed.value.type == "CHECKPOINT_CORRUPT"
    assert failed.value.non_retryable is False
    assert guest_log == []


def test_a_format_outside_reads_is_unreadable_and_the_guest_never_starts(tmp_path, guest_log):
    store = MemoryStore()
    reference, _ = stored_checkpoint(store, step=4, format_version=3)
    with pytest.raises(ApplicationError) as failed:
        run_task(task_resuming(reference), store, tmp_path)
    assert failed.value.type == "checkpoint_format_unreadable"
    assert "format 3" in str(failed.value)
    assert failed.value.non_retryable is True
    assert guest_log == []


def test_a_format_the_build_info_reads_resumes_when_the_worker_knows_no_formats(
    tmp_path, guest_log
):
    store = MemoryStore()
    # checkpointing.json reads the formats 1 and 2 and writes only 2.
    reference, data = stored_checkpoint(store, step=4, format_version=1)
    build_info = stored_build_info(store, "checkpointing.json")
    run_task(task_resuming(reference, build_info), store, tmp_path, reads=None)
    assert guest_log == [(True, data)]


def test_a_format_outside_the_build_info_reads_is_unreadable_when_the_worker_knows_no_formats(
    tmp_path, guest_log
):
    store = MemoryStore()
    reference, _ = stored_checkpoint(store, step=4, format_version=3)
    build_info = stored_build_info(store, "checkpointing.json")
    with pytest.raises(ApplicationError) as failed:
        run_task(task_resuming(reference, build_info), store, tmp_path, reads=None)
    assert failed.value.type == "checkpoint_format_unreadable"
    assert "format 3 is not among the formats [1, 2]" in str(failed.value)
    assert guest_log == []


def test_a_build_info_without_formats_reads_no_checkpoint(tmp_path, guest_log):
    store = MemoryStore()
    reference, _ = stored_checkpoint(store, step=4, format_version=1)
    # workloads.json declares no checkpoint formats.
    build_info = stored_build_info(store, "workloads.json")
    with pytest.raises(ApplicationError) as failed:
        run_task(task_resuming(reference, build_info), store, tmp_path, reads=None)
    assert failed.value.type == "checkpoint_format_unreadable"
    assert guest_log == []


def straight_digest(tmp_path):
    """The last checkpoint line of a guest that runs the whole count without stopping."""
    return last_line(tmp_path / "straight", resume=None)


def last_line(work: Path, resume: Path | None) -> dict:
    work.mkdir(parents=True)
    argv = [sys.executable, "-m", GUEST, "--ckpt", str(work), "--interval", "2",
            "--total", str(TOTAL), "--step-s", "0.001"]  # fmt: skip
    if resume is not None:
        argv += ["--resume", str(resume)]
    context = Context(store=None, scratch=work, slot_memory_mib=384)
    _, tail, _ = asyncio.run(simulate._run(argv, work, context, LineParser()))
    lines = [x for x in tail.decode().splitlines() if x.startswith("CHECKPOINT")]
    return json.loads(lines[-1].split(" ", 1)[1])


def test_a_resumed_run_finishes_with_the_digest_of_the_straight_run(tmp_path):
    store = MemoryStore()
    reference, _ = stored_checkpoint(store, step=4)
    restored = tmp_path / "work" / RESUME
    restore(store, reference, restored, READS)
    resumed = last_line(tmp_path / "resumed", resume=restored)
    straight = straight_digest(tmp_path)
    assert resumed["sha256"] == straight["sha256"]
    assert resumed["progress"] == straight["progress"] == 1.0
