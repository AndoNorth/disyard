"""The job of the scenarios: a compile of the workload library, one checkpointed `paced_sim`
task over its component, and an aggregate over the result."""

from ..clients import api
from . import DUTY_PCT, HEARTBEAT_EVERY, INTERVAL_S, PACE, REAL_S, SIM_SECONDS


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
