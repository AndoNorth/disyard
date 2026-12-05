"""A guest process that follows contracts/checkpoint, for tests of the worker and the workflow.

It counts to `total` and its whole state is the count, so a run that resumes from a checkpoint
ends with the result of a run that never stopped. It is a native process that sleeps `step_s`
between steps, polls a stop marker that another process creates, and always exits 0 as the
contract says. A test or the worker launches it with `python -m` and a real guest replaces it
without changing what is asserted about its files and lines.
"""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from ..checkpoint_models import STOP_MARKER, TEMP_SUFFIX

OBJECT = "checkpoint.bin"
FORMAT_VERSION = 1
STEP_S = 0.002
# A run that the worker stops needs seconds between the checkpoint line and the end of the work,
# so a loaded machine still creates the marker before the guest finishes.
STOPPED_RUN_STEP_S = 0.05


@dataclass(frozen=True)
class GuestRun:
    stderr: str
    exit_class: str
    result: int


def checkpoint(ckpt: Path, total: int, step: int, sequence: int) -> str:
    data = json.dumps({"step": step}, sort_keys=True).encode()
    temp = ckpt / f"{OBJECT}{TEMP_SUFFIX}"
    temp.write_bytes(data)
    temp.rename(ckpt / OBJECT)
    line = {
        "format_version": FORMAT_VERSION,
        "path": OBJECT,
        "progress": step / total,
        "sequence": sequence,
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    return "CHECKPOINT " + json.dumps(line, sort_keys=True, separators=(",", ":"))


def guest(ckpt: Path, resume: Path | None, interval: int, total: int, step_s: float) -> None:
    step = json.loads((resume / OBJECT).read_bytes())["step"] if resume else 0
    print("starting fake", file=sys.stderr, flush=True)
    sequence = 0
    while step < total:
        time.sleep(step_s)
        step += 1
        stopping = (ckpt / STOP_MARKER).exists()
        if step % interval == 0 or step == total or stopping:
            sequence += 1
            print(checkpoint(ckpt, total, step, sequence), file=sys.stderr, flush=True)
        if stopping:
            return


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ckpt", type=Path, required=True)
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--interval", type=int, required=True)
    parser.add_argument("--total", type=int, default=100)
    parser.add_argument("--step-s", type=float, default=STEP_S)
    args = parser.parse_args(argv)
    guest(args.ckpt, args.resume, args.interval, args.total, args.step_s)
    return 0


class FakeCheckpointingGuest:
    """Launches the guest process and plays the worker: the stop marker and the exit class."""

    def __init__(self, total: int = 100) -> None:
        self.total = total

    def run(
        self,
        interval_s: int,
        ckpt: Path,
        resume: Path | None = None,
        stop_after_lines: int | None = None,
    ) -> GuestRun:
        """One attempt. `resume` is the mounted /resume or None. After `stop_after_lines`
        CHECKPOINT lines have appeared on stderr the worker's part creates the marker."""
        command = [
            sys.executable, "-m", __name__,
            "--ckpt", str(ckpt), "--interval", str(interval_s), "--total", str(self.total),
            "--step-s", str(STEP_S if stop_after_lines is None else STOPPED_RUN_STEP_S),
        ]  # fmt: skip
        if resume is not None:
            command += ["--resume", str(resume)]
        process = subprocess.Popen(command, stderr=subprocess.PIPE, text=True)
        assert process.stderr is not None
        lines = []
        seen = 0
        for line in process.stderr:
            lines.append(line)
            seen += line.startswith("CHECKPOINT")
            if stop_after_lines is not None and seen == stop_after_lines:
                (ckpt / STOP_MARKER).write_bytes(b"")
        if process.wait() != 0:
            raise RuntimeError("the guest exited with a failure: " + "".join(lines))
        last = json.loads([x for x in lines if x.startswith("CHECKPOINT")][-1].split(" ", 1)[1])
        step = round(last["progress"] * self.total)
        stopped = (ckpt / STOP_MARKER).exists() and step < self.total
        return GuestRun("".join(lines), "stopped" if stopped else "ok", step)


if __name__ == "__main__":
    sys.exit(main())
