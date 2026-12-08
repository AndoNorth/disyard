"""What a scenario concludes from the progress values it read, kept apart from the platform so the
rules have unit tests."""

import json
from dataclasses import dataclass

import yaml
from dsy_faults.bounds import REPO_ROOT

POOLS = REPO_ROOT / "contracts/temporal/pools.yaml"


def heartbeat_period_s() -> float:
    """The heartbeat period of the simulate pool, which is how long a checkpoint reference may sit
    in a worker before the heartbeat that delivers it: a hard kill loses the checkpoints written
    since the last delivered beat."""
    return float(yaml.safe_load(POOLS.read_text())["pools"]["simulate"]["heartbeat_s"])


def allowance(interval_s: float, heartbeat_s: float, real_s: float) -> float:
    """The most progress a hard kill may lose, one interval plus one heartbeat period of a job that
    lasts `real_s` real seconds."""
    return (interval_s + heartbeat_s) / real_s


@dataclass(frozen=True)
class Loss:
    """The progress the guest had when its worker died, and the progress its next attempt
    resumed from."""

    at_kill: float
    resumed: float

    @property
    def lost(self) -> float:
        """Progress the guest did that no checkpoint held, never below 0."""
        return max(0.0, self.at_kill - self.resumed)


def checkpoint_progress(metadata: bytes) -> float:
    """The progress a checkpoint's `checkpoint.json` records."""
    return float(json.loads(metadata)["progress"])


def heartbeat_progress(details: dict | None) -> float | None:
    """The guest progress in the details of a heartbeat, None before the first beat of the guest."""
    return None if details is None else details.get("progress")
