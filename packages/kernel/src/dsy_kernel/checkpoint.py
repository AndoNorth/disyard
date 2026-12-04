"""The guest's side of the checkpoint contract of contracts/checkpoint."""

from ._stub import not_implemented

STUBBED = ("write_checkpoint", "resume_file", "stop_requested")


def write_checkpoint(
    directory: str, name: str, data: bytes, sequence: int, progress: float, format_version: int
) -> None:
    """Writes `name` below `directory` through a temp file and a rename, then prints its line."""
    raise not_implemented("G")


def resume_file(directory: str, name: str) -> bytes | None:
    """The bytes of the checkpoint mounted for this attempt, None when none was mounted."""
    raise not_implemented("G")


def stop_requested(marker: str) -> bool:
    """Whether the worker raised the stop marker."""
    raise not_implemented("G")
