"""The seeded fault that pauses the soak's 60 h job. The job's bundle is the load's own, with
paced_sim edited to raise at the first slice that ends at or after the planned pause, the way the
checkpoint scenario that fails at 97 percent edits it. The retry from the last checkpoint raises
again, so the job pauses with that checkpoint kept, and the patched resume, whose bundle is the
library unedited, continues from it.

The pause is planned on the run's clock, so the fault fires at an instant of the wall clock, never
at a simulated second: the job's simulated clock trails the run by its start delay and by every
retry, which the pause's wait cannot absorb.

`python -m dsy_characterize.soak.fault --fail-at EPOCH_S <preset> [dsy-load run flags]` is
`dsy-load run` with every bundle of the preset carrying the fault.
"""

import argparse
import io
import sys
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from dsy_loadgen.client import Sources
from dsy_loadgen.commands import run
from dsy_workloads import bundle

from . import patch

MODULE = "dsy_workloads/paced_sim.py"
ANCHOR = b"        second = until\n"
MESSAGE = "injected failure at the planned pause"


def fail_at(files: dict[str, bytes], epoch_s: int) -> None:
    """Edits the bundle's files in place so paced_sim raises at the first slice that ends at or
    after `epoch_s`, in seconds since the Unix epoch."""
    source = files[MODULE]
    if source.count(ANCHOR) != 1:
        raise ValueError(f"{MODULE} no longer holds the one line the failure is added after")
    failure = f'        if time.time() >= {epoch_s}:\n            raise RuntimeError("{MESSAGE}")\n'
    files[MODULE] = source.replace(ANCHOR, ANCHOR + failure.encode())


def with_fault(data: bytes, epoch_s: int) -> bytes:
    """The bundle `data` with the fault at `epoch_s`, every other file unchanged."""
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        files = {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()}
    fail_at(files, epoch_s)
    with tempfile.TemporaryDirectory(prefix="dsy-soak-fault-") as work:
        return bundle.pack(Path(work), files).read_bytes()


class FaultedSources(Sources):
    """The load's bundles, each with the fault at `epoch_s`."""

    def __init__(self, epoch_s: int):
        super().__init__()
        self.epoch_s = epoch_s
        self._faulted: dict[tuple[str, int], tuple[bytes, dict]] = {}

    def get(self, name: str, variant: int) -> tuple[bytes, dict]:
        if (name, variant) not in self._faulted:
            data = with_fault(super().get(name, variant)[0], self.epoch_s)
            self._faulted[(name, variant)] = (data, patch.reference(data))
        return self._faulted[(name, variant)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m dsy_characterize.soak.fault")
    parser.add_argument(
        "--fail-at",
        type=int,
        required=True,
        metavar="EPOCH_S",
        help="the second since the Unix epoch at which paced_sim raises",
    )
    run.add_arguments(parser)
    args = parser.parse_args(argv)
    when = datetime.fromtimestamp(args.fail_at, UTC)
    print(f"paced_sim raises from {when:%Y-%m-%dT%H:%M:%SZ}", flush=True)
    return run.run(args, FaultedSources(args.fail_at))


if __name__ == "__main__":
    sys.exit(main())
