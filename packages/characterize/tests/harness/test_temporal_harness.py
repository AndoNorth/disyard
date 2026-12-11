"""The Temporal-only harness against throwaway Temporal and Postgres containers.

Intent: spec section 4, issue H.3. A row of 500 jobs completes with its peaks read and passes the
report contract, a Temporal short of memory is named and the run aborted with the container still
up (the wedge of spike S3b, where `OOMKilled` stays false), and no container outlives a run.
"""

import asyncio
import json
import subprocess

import pytest
from dsy_characterize.harness.driver import run_row
from dsy_characterize.harness.result import to_report
from dsy_characterize.harness.temporal import LABEL, Limits, stack

pytestmark = pytest.mark.integration

# Temporal at this limit with its default caches wedges within a few minutes at 100 jobs in flight.
# Docker's default swap allowance, as large as the limit, runs out five to eight minutes in and
# the container is OOM killed, which on a fast host comes before the wedge. 2 GiB of memory and
# swap keeps it swapping until it wedges.
STARVED = Limits(temporal_mib=350, capped_caches=False, temporal_swap_mib=2048)
# Before it wedges, the starved Temporal crawls at about the stall floor, so the stall lands from
# two minutes in to past five, by host. The row ends by its own cap, and pytest's hang guard sits
# past that cap with room for the stack's start and removal.
STARVED_CAP_S = 900


def harness_containers() -> list[str]:
    out = subprocess.run(
        ["docker", "ps", "-aq", "--filter", f"label={LABEL}"],
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.split()


def test_500_jobs_complete_and_the_report_passes_the_contract(tmp_path, check_baseline):
    assert harness_containers() == []

    with stack(Limits()) as s:
        result = asyncio.run(run_row(s, 500))

    assert (result.result, result.completed, result.failed) == ("completed", 500, 0)
    assert result.first_limit is None
    assert result.peak_memory_mib["temporal"] > 0
    assert result.peak_disk_mib["postgres"] > 0
    report = tmp_path / "report.json"
    report.write_text(json.dumps(to_report(result).to_json_data()))
    checked = check_baseline(report, "report")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert harness_containers() == []


@pytest.mark.timeout(STARVED_CAP_S + 300)
def test_a_starved_temporal_is_named_and_the_run_aborts_with_the_container_up():
    with stack(STARVED) as s:
        result = asyncio.run(run_row(s, 20_000, time_cap_s=STARVED_CAP_S))

        assert result.result == "stalled"
        assert result.first_limit is not None
        assert (result.first_limit.component, result.first_limit.signal) == (
            "temporal",
            "memory_stall",
        )
        assert result.completed < 20_000
        assert s.running(s.temporal)
        assert not any(sample.oom_killed for sample in result.temporal_samples)
    assert harness_containers() == []
