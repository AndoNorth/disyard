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


def paced_job(source: dict, seed: int = 1, interval_s: int = INTERVAL_S) -> dict:
    """The template of a 10 minute job that checkpoints every `interval_s` real seconds."""
    simulate = {
        "workload": "paced_sim",
        "seed": seed,
        "args": {
            "sim_seconds": SIM_SECONDS,
            "pace": PACE,
            "duty_pct": DUTY_PCT,
            "heartbeat_every": HEARTBEAT_EVERY,
        },
    }
    document = api.template(source, simulate, checkpoint=True)
    task = document["tasks"]["sim"]
    task["checkpoint_interval_s"] = interval_s
    # The run time of the segment: the job lasts REAL_S and a kill adds the work it repeats.
    task["run_timeout_s"] = 3 * REAL_S
    return document
