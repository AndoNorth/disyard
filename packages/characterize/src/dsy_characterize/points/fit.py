"""`python -m dsy_characterize.points.fit <file>`: scales the simulate pool to 2, prints and writes
whether both pods came up Ready and where, then scales it back to 1.

It is the first acceptance line of the throughput point on its own, for a reader who needs the
answer before the sweep runs. It needs the cluster lock like any other injection."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

from . import cluster_live
from .live import SIMULATE, scale_and_wait
from .sweeps import fit_line, slot_fit


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: fit <output file>", file=sys.stderr)
        return 2
    ctx = SimpleNamespace(data_dir=Path(argv[0]).parent)
    with cluster_live(ctx) as (live, _):
        try:
            pods = scale_and_wait(live, SIMULATE, 2)
            fit = slot_fit(live, 2, pods)
        finally:
            scale_and_wait(live, SIMULATE, 1)
    print(fit_line(fit))
    Path(argv[0]).write_text(json.dumps(fit, indent=1))
    return 0 if fit["ready"] == 2 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
