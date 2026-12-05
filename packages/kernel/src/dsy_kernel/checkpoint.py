"""The guest's side of the checkpoint contract of contracts/checkpoint.

Every function takes its paths and values as arguments and keeps no state, so two calls with the
same inputs write the same file and print the same line.
"""

import hashlib
import json
import os
import sys

LINE_WORD = "CHECKPOINT"
TEMP_SUFFIX = ".tmp"


def checkpoint_line(
    path: str, data: bytes, sequence: int, progress: float, format_version: int
) -> str:
    """The line of a checkpoint: the word, then compact JSON with its keys in sorted order."""
    payload = {
        "format_version": format_version,
        "path": path,
        "progress": progress,
        "sequence": sequence,
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    return f"{LINE_WORD} " + json.dumps(payload, sort_keys=True, separators=(",", ":"))


def write_checkpoint(
    directory: str, name: str, data: bytes, sequence: int, progress: float, format_version: int
) -> None:
    """Writes `name` below `directory` through a temp file and a rename, then prints its line."""
    line = checkpoint_line(name, data, sequence, progress, format_version)
    final = os.path.join(directory, name)
    temp = final + TEMP_SUFFIX
    with open(temp, "wb") as handle:
        handle.write(data)
        handle.flush()
        # A rename is atomic in the namespace but not durable without the data on disk first.
        os.fsync(handle.fileno())
    os.rename(temp, final)
    print(line, file=sys.stderr, flush=True)


def resume_file(directory: str, name: str) -> bytes | None:
    """The bytes of the checkpoint mounted for this attempt, None when none was mounted."""
    try:
        with open(os.path.join(directory, name), "rb") as handle:
            return handle.read()
    except FileNotFoundError:
        return None


def stop_requested(marker: str) -> bool:
    """Whether the worker raised the stop marker."""
    return os.path.exists(marker)
