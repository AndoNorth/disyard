"""The start of a resumed task: the checkpoint the request names is verified and placed at
/resume before the guest starts, so a guest never meets a checkpoint it cannot trust or read."""

from pathlib import Path

from dsy_artifactclient.checkpoint import DATA_NAME, verify_checkpoint
from dsy_artifactclient.client import ArtifactClient, kind_caps
from dsy_artifactclient.errors import ArtifactCorrupt
from dsy_runtime.classify import Classified
from dsy_runtime.models import BuildInfo
from pydantic import ValidationError

FAILURE_CLASS = "checkpoint_format_unreadable"


class FormatUnreadable(Exception):
    """A checkpoint whose format the module's build info does not list in `reads`. Nothing is
    wrong with the checkpoint, so it stays and the job pauses for a patch that reads it."""

    def classified(self) -> Classified:
        return Classified(FAILURE_CLASS, True, f"{FAILURE_CLASS}: {self}")


def module_reads(store: ArtifactClient, reference, deadline: float | None = None) -> list[int]:
    """The checkpoint formats the module of the build-info `reference` reads. A module that
    declares no formats does not checkpoint, so it reads none."""
    body = store.get_bytes(reference, kind_caps()["build-info"], deadline=deadline)
    try:
        info = BuildInfo.model_validate_json(body)
    except ValidationError as error:
        raise ArtifactCorrupt(f"{reference.uri} is not a build-info: {error}") from error
    return [] if info.checkpoint_formats is None else info.checkpoint_formats.reads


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
    because the task input names no build-info to compare with, and the guest meets the format
    itself."""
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
