"""The job of the scenarios: a compile of the workload library, one checkpointed `paced_sim`
task over its component, and an aggregate over the result."""

import tempfile
from pathlib import Path

from dsy_workloads import bundle

from ..clients import api
from . import DUTY_PCT, HEARTBEAT_EVERY, INTERVAL_S, PACE, REAL_S, SIM_SECONDS


def source_bundle(variant: str) -> bytes:
    """The workload library bundle of `variant` with the checkpoint formats the library declares.
    Without them the compile records no formats in the build info, and a resume is refused as
    checkpoint_format_unreadable because a module that declares none reads none."""
    with tempfile.TemporaryDirectory(prefix="dsy-bundle-") as work:
        written = bundle.write(Path(work), variant, bundle.CHECKPOINT_FORMATS)
        return written.read_bytes()


def paced_job(source: dict, seed: int = 1) -> dict:
    """The template of a 10 minute job that checkpoints every INTERVAL_S real seconds."""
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
    task["checkpoint_interval_s"] = INTERVAL_S
    # The run time of the segment: the job lasts REAL_S and a kill adds the work it repeats.
    task["run_timeout_s"] = 3 * REAL_S
    return document
