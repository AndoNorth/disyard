"""The job of the scenarios: a compile of the workload library, one checkpointed `paced_sim`
task over its component, and an aggregate over the result."""

import tempfile
from collections.abc import Callable
from pathlib import Path

from dsy_workloads import bundle

from ..clients import api
from . import DUTY_PCT, HEARTBEAT_EVERY, INTERVAL_S, PACE, REAL_S, SIM_SECONDS


def source_bundle(
    variant: str,
    edit: Callable[[dict[str, bytes]], None] | None = None,
    formats: dict[str, list[int]] | None = None,
) -> bytes:
    """The workload library bundle of `variant` with the checkpoint formats the library declares,
    or `formats` when given, after `edit` changed its files in place. Without formats the compile
    records none in the build info, and a resume is refused as checkpoint_format_unreadable because
    a module that declares none reads none."""
    files = bundle.files(variant, formats or bundle.CHECKPOINT_FORMATS)
    if edit is not None:
        edit(files)
    with tempfile.TemporaryDirectory(prefix="dsy-bundle-") as work:
        return bundle.pack(Path(work), files).read_bytes()


def paced_args(sim_seconds: int = SIM_SECONDS, pace: int = PACE) -> dict:
    return {
        "sim_seconds": sim_seconds,
        "pace": pace,
        "duty_pct": DUTY_PCT,
        "heartbeat_every": HEARTBEAT_EVERY,
    }


def paced_job(
    source: dict,
    seed: int = 1,
    interval_s: int = INTERVAL_S,
    sim_seconds: int = SIM_SECONDS,
    pace: int = PACE,
    segment_s: int | None = None,
    run_timeout_s: int = 3 * REAL_S,
    retries: int | None = None,
) -> dict:
    """The template of a job over `sim_seconds` of simulated time that checkpoints every
    `interval_s` real seconds, by default the 10 minute job of the scenarios."""
    simulate = {"workload": "paced_sim", "seed": seed, "args": paced_args(sim_seconds, pace)}
    document = api.template(source, simulate, checkpoint=True)
    task = document["tasks"]["sim"]
    task["checkpoint_interval_s"] = interval_s
    if segment_s is not None:
        task["segment_s"] = segment_s
    # The whole run across segments: the job's real time plus the work its kills repeat.
    task["run_timeout_s"] = run_timeout_s
    if retries is not None:
        task["retries"] = retries
    return document
