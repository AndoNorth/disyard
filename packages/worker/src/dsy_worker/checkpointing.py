"""What the worker does with each CHECKPOINT line of a guest: verify the file, upload it, and only
then let a heartbeat carry the reference, so a pointer never names a missing object."""

import asyncio
import hashlib
import time
from pathlib import Path

from dsy_artifactclient.checkpoint import verify_checkpoint, write_checkpoint
from dsy_artifactclient.client import ArtifactClient, Deadline, Prepared, kind_caps
from dsy_artifactclient.errors import ArtifactError, ArtifactNotFound
from dsy_artifactclient.keys import attempt_key, bucket_of
from dsy_events.models import AttemptReference, CheckpointReference, ProducerRef
from dsy_runtime.checkpoint_models import CheckpointLine
from dsy_runtime.checkpoint_parser import Malformed
from dsy_runtime.classify import Classified

from .metrics import Metrics
from .pools import Context

FAILURE_CLASS = "checkpoint_upload_failed"
KIND = "checkpoint"
DATA_NAME = "data.bin"
CHUNK = 1024 * 1024


class UploadFailed(Exception):
    """A checkpoint that could not be stored: the platform's failure, not the guest's."""

    def classified(self) -> Classified:
        return Classified(FAILURE_CLASS, False, f"{FAILURE_CLASS}: {self}")


class Guarded:
    """The store with every attempt put refused over an object that exists (`If-None-Match: *`).

    The artifact client sends the guard only for content-addressed puts and takes a refused put
    for a success, so the guard is put here and the caller verifies what a refusal left."""

    def __init__(self, store: ArtifactClient):
        self._store = store

    def __getattr__(self, name):
        return getattr(self._store, name)

    def put_attempt(
        self, source, kind, name, producer, tenant, batch, seed=None, segment=None,
        deadline=None, progress=None,
    ) -> AttemptReference:  # fmt: skip
        store = self._store
        key = attempt_key(kind, name, producer, tenant, batch, seed, segment)
        limit = Deadline(store.retry, deadline)
        prepared = Prepared(source, kind_caps()[kind], store.chunk_bytes, limit)
        try:
            prepared.hash_through(limit)
            sha256, size = store._upload(bucket_of(kind), key, prepared, prepared, limit, progress)
        finally:
            prepared.close()
        return AttemptReference(
            uri=f"s3://{bucket_of(kind)}/{key}",
            sha256=sha256,
            size=size,
            name=name,
            kind=kind,
            producer=producer,
        )


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(CHUNK):
            sha.update(chunk)
    return sha.hexdigest()


class Uploader:
    """Uploads the checkpoints of one attempt, each under a segment of its own, its sequence."""

    def __init__(
        self,
        store: ArtifactClient,
        directory: Path,
        producer: ProducerRef,
        tenant: str,
        batch: str,
        seed: int | str,
        wasm_sha256: str,
        metrics: Metrics | None,
    ):
        self.store = store
        self.guarded = Guarded(store) if isinstance(store, ArtifactClient) else store
        self.directory = directory
        self.where = (producer, tenant, batch, seed)
        self.wasm_sha256 = wasm_sha256
        self.metrics = metrics

    async def commit(
        self, line: CheckpointLine, context: Context
    ) -> Malformed | UploadFailed | None:
        """Verifies and uploads the file of `line`, then sets it as the checkpoint of `context`
        and heartbeats it. Returns what ended the attempt, None when the checkpoint is stored."""
        began = time.monotonic()
        file = self.directory / line.path
        try:
            actual = await asyncio.to_thread(digest, file)
        except OSError as error:
            return Malformed(line.path, f"file-missing: {error}")
        if actual != line.sha256:
            return Malformed(
                line.path, f"digest-mismatch: {line.path} is {actual}, not {line.sha256}"
            )
        try:
            reference = await asyncio.to_thread(self._store, file, line)
        except (ArtifactError, OSError) as error:
            if self.metrics is not None:
                self.metrics.checkpoint_upload_failed()
            return UploadFailed(f"{line.path} of sequence {line.sequence}: {error}")
        if self.metrics is not None:
            self.metrics.checkpoint_uploaded(time.monotonic() - began)
        context.checkpoint = reference
        context.checkpointed_at = time.monotonic()
        if context.beat_now is not None:
            context.beat_now()
        return None

    def _store(self, file: Path, line: CheckpointLine) -> CheckpointReference:
        segment = str(line.sequence)
        meta = {
            "format_version": line.format_version,
            "progress": line.progress,
            "wasm_sha256": self.wasm_sha256,
            "path": line.path,
        }
        taken = self._exists(segment)
        reference = write_checkpoint(self.guarded, file, *self.where, segment, meta)
        if taken:
            # The guard refused the writes over the earlier ones, so this reference is only as
            # good as what the store holds: it is read back through the hash check, and a
            # difference is a checkpoint corrupt, which is a failed upload.
            verify_checkpoint(self.store, reference)
        return reference

    def _exists(self, segment: str) -> bool:
        """Whether the data object of this checkpoint is stored, from an upload cut short or a
        put the client repeated. Only the uri of the reference is read."""
        producer, tenant, batch, seed = self.where
        key = attempt_key(KIND, DATA_NAME, producer, tenant, batch, seed, segment)
        probe = AttemptReference(
            uri=f"s3://{bucket_of(KIND)}/{key}",
            sha256="0" * 64,
            size=0,
            name=DATA_NAME,
            kind=KIND,
            producer=producer,
        )
        try:
            self.store.head(probe)
        except ArtifactNotFound:
            return False
        return True
