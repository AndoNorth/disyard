"""A guest that follows contracts/checkpoint, for tests of the worker and the workflow.

It counts to `total` and its whole state is the count, so a run that resumes from a checkpoint
ends with the result of a run that never stopped. It runs in the calling process and takes no real
time, so it proves the contract's files and lines and nothing about a native guest process.
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from ..checkpoint_models import STOP_MARKER, TEMP_SUFFIX

OBJECT = "checkpoint.bin"
FORMAT_VERSION = 1


@dataclass(frozen=True)
class GuestRun:
    stderr: str
    exit_class: str
    result: int


class FakeCheckpointingGuest:
    """`total` steps, a checkpoint every `interval_s` of them."""

    def __init__(self, total: int = 100) -> None:
        self.total = total

    def run(
        self, interval_s: int, ckpt: Path, resume: Path | None = None, stop_at: int | None = None
    ) -> GuestRun:
        """One attempt: `resume` is the mounted /resume or None, and `stop_at` makes the fake create
        the stop marker after that many steps, in place of the worker that creates it."""
        step = 0
        if resume is not None:
            step = json.loads((resume / OBJECT).read_bytes())["step"]
        lines = ["starting fake"]
        sequence = 0
        ran = 0
        while step < self.total:
            step += 1
            ran += 1
            if stop_at is not None and ran == stop_at:
                (ckpt / STOP_MARKER).write_bytes(b"")
            stopping = (ckpt / STOP_MARKER).exists()
            if step % interval_s == 0 or step == self.total or stopping:
                sequence += 1
                lines.append(self._checkpoint(ckpt, step, sequence))
            if stopping and step < self.total:
                return GuestRun("\n".join(lines) + "\n", "stopped", step)
        return GuestRun("\n".join(lines) + "\n", "ok", step)

    def _checkpoint(self, ckpt: Path, step: int, sequence: int) -> str:
        data = json.dumps({"step": step}, sort_keys=True).encode()
        temp = ckpt / f"{OBJECT}{TEMP_SUFFIX}"
        temp.write_bytes(data)
        temp.rename(ckpt / OBJECT)
        line = {
            "format_version": FORMAT_VERSION,
            "path": OBJECT,
            "progress": step / self.total,
            "sequence": sequence,
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        return "CHECKPOINT " + json.dumps(line, sort_keys=True, separators=(",", ":"))
