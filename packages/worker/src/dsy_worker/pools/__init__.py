"""The task path of each pool, `dsy_worker.pools.<pool>.run(task, context)`, and the context the
activity hands it."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from dsy_artifactclient.client import ArtifactClient
from dsy_events.models import CheckpointReference

from ..metrics import Metrics


@dataclass
class Context:
    """What a task path runs with. The path sets `beat` to each progress beat it parses, and the
    activity heartbeats the latest one. `checkpoint` is the latest checkpoint the path has
    uploaded, which every heartbeat and every failure of the task carries; the path calls
    `beat_now` right after it sets one, so the reference does not wait for the next period.
    `checkpointed_at` is the monotonic time of that upload, or of the start of a task that
    checkpoints and has uploaded none, and None for a task that does not checkpoint; the
    heartbeats report the checkpoint age from it.
    `checkpoint_reads` is what a resume checks the format of its checkpoint against.
    `metrics` is where a path counts what only it can see."""

    store: ArtifactClient
    scratch: Path
    slot_memory_mib: int
    mirror: str | None = None
    beat: dict | None = None
    metrics: Metrics | None = None
    checkpoint: CheckpointReference | None = None
    checkpointed_at: float | None = None
    beat_now: Callable[[], None] | None = None
    # The checkpoint formats the module of the task reads, from the build-info its task input
    # names, or None when the input names none.
    checkpoint_reads: list[int] | None = None
