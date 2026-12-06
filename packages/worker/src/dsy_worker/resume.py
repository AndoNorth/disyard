"""The start of a resumed task: the checkpoint the request names is verified and placed at
/resume before the guest starts, so a guest never meets a checkpoint it cannot trust or read."""

from pathlib import Path

from dsy_artifactclient.checkpoint import DATA_NAME, verify_checkpoint
from dsy_artifactclient.client import ArtifactClient
from dsy_runtime.classify import Classified

FAILURE_CLASS = "checkpoint_format_unreadable"


class FormatUnreadable(Exception):
    """A checkpoint whose format the module's build info does not list in `reads`. Nothing is
    wrong with the checkpoint, so it stays and the job pauses for a patch that reads it."""

    def classified(self) -> Classified:
        return Classified(FAILURE_CLASS, True, f"{FAILURE_CLASS}: {self}")


def restore(
    store: ArtifactClient,
    reference,
    directory: Path,
    reads: list[int] | None,
    deadline: float | None = None,
) -> None:
    """Verifies the checkpoint of `reference` through its hashes, checks its format against
    `reads`, and writes its file into `directory` under the name the guest gave it.

    A damaged checkpoint raises `CheckpointCorrupt`. With no `reads` the format is not checked,
    because the worker has no build info to compare with, and the guest meets the format itself."""
    verified = verify_checkpoint(store, reference, deadline)
    if reads is not None and verified.format_version not in reads:
        raise FormatUnreadable(
            f"format {verified.format_version} is not among the formats {sorted(reads)} "
            "the module reads"
        )
    directory.mkdir(parents=True, exist_ok=True)
    [data] = verified.objects
    name = Path(verified.path or DATA_NAME)
    if name.is_absolute() or ".." in name.parts:
        raise FormatUnreadable(f"the checkpoint names {name}, which is not inside /resume")
    (directory / name).parent.mkdir(parents=True, exist_ok=True)
    store.get(data, directory / name, deadline=deadline)
