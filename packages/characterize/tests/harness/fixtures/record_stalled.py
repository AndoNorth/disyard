"""Records `stalled.json` from the harness: a Temporal that wedges instead of being OOM killed.

    nix develop -c uv run --frozen python \
        packages/characterize/tests/harness/fixtures/record_stalled.py

Temporal gets 2 GiB with its default cache keys, Postgres 1 GiB, one CPU each and Docker's default
swap allowance, as spike S3b's wedged row. The run keeps sampling for `AFTER_LIMIT_S` past the
first limit, so the fixture holds the stalled tail a detector that waits for an OOM kill sits in.
It needs about 18 GiB free, so run it inside the host's load line.
"""

import asyncio
import dataclasses
import json
from pathlib import Path

from dsy_characterize.harness.driver import IN_FLIGHT, SAMPLE_INTERVAL_S, run_row
from dsy_characterize.harness.limit import Sample
from dsy_characterize.harness.temporal import Limits, stack

OUT = Path(__file__).with_name("stalled.json")
JOBS = 100_000
AFTER_LIMIT_S = 700.0
TIME_CAP_S = 4000.0


def main() -> None:
    limits = Limits(temporal_mib=2048, postgres_mib=1024, capped_caches=False)
    with stack(limits) as s:
        result = asyncio.run(run_row(s, JOBS, after_limit_s=AFTER_LIMIT_S, time_cap_s=TIME_CAP_S))
    if result.first_limit is None or result.first_limit.signal != "memory_stall":
        raise SystemExit(f"the run did not stall on memory: {result.first_limit}")
    # One series per run, as the first recording had: Temporal's counters with Postgres' volume.
    samples = [
        dataclasses.asdict(
            Sample(
                t.t,
                t.completed,
                t.in_flight,
                t.memory_max,
                t.oom_killed,
                p.volumes_pct,
                t.timeouts_15m,
            )
        )
        for t, p in zip(result.temporal_samples, result.postgres_samples, strict=True)
    ]
    OUT.write_text(
        json.dumps(
            {
                "component": "temporal",
                "recorded": (
                    "Temporal 1.32.2 and Postgres 16.14 containers, 2 GiB, Temporal's default "
                    "cache keys, Docker's default swap allowance, 1 CPU each, "
                    f"{SAMPLE_INTERVAL_S:g} s samples, {result.elapsed_s:,.0f} s of load at "
                    f"{IN_FLIGHT} jobs in flight, recorded by the harness of "
                    "dsy_characterize.harness; the run is stopped "
                    f"{AFTER_LIMIT_S:.0f} s after the first limit with OOMKilled false"
                ),
                "samples": samples,
            },
            indent=1,
        )
        + "\n"
    )
    print(f"{len(samples)} samples, first limit {result.first_limit}, wrote {OUT}")


if __name__ == "__main__":
    main()
