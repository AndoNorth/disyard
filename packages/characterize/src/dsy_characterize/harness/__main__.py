"""`python -m dsy_characterize.harness`: one row of the Temporal-only harness.

Prints the row and, beside it, spike S3b's figure for the same configuration: a different host
and a different run, so it is printed for the reader and never asserted.
"""

import argparse
import asyncio
import json
from pathlib import Path

from .driver import run_row
from .result import summary, to_report
from .temporal import Limits, _docker, stack

# Both caps, 2 GiB, 100,000 jobs, jobs per second (docs/delivery/spikes/temporal.md).
SPIKE_S3B_JOBS_PER_S = 32.4


def main() -> int:
    ap = argparse.ArgumentParser(prog="dsy_characterize.harness")
    ap.add_argument("--jobs", type=int, required=True)
    ap.add_argument("--temporal-mib", type=int, default=2048)
    ap.add_argument("--postgres-mib", type=int, default=1024)
    ap.add_argument("--default-caches", action="store_true", help="leave both cache keys unset")
    ap.add_argument("--time-cap", type=float, help="end the run after this many seconds")
    ap.add_argument("--out", type=Path, help="write the report here")
    args = ap.parse_args()
    limits = Limits(
        temporal_mib=args.temporal_mib,
        postgres_mib=args.postgres_mib,
        capped_caches=not args.default_caches,
    )
    with stack(limits) as s:
        others = len(_docker("ps", "-q").split()) - 2
        result = asyncio.run(run_row(s, args.jobs, time_cap_s=args.time_cap))
    print(summary(result))
    print(f"spike S3b, both caps, 2 GiB, 100,000 jobs, other host: {SPIKE_S3B_JOBS_PER_S} jobs/s")
    if args.out:
        args.out.write_text(
            json.dumps(to_report(result, other_containers=others).to_json_data(), indent=2)
        )
    return 0 if result.result == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
