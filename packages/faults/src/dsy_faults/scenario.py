"""The models of the scenario contract: a catalogue entry and the record of one run.

contracts/scenario/*.schema.json is generated from these models by `python -m dsy_faults.gen`.
"""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# The 27 scenarios of the epic, by the names of section 1.1 of the breakdown spec.
SCENARIOS = (
    "worker_crash_mid_task",
    "worker_restart",
    "engine_outage",
    "scheduler_restart",
    "broker_restart",
    "intake_redelivery",
    "controller_crash_windows",
    "poison_intake_message",
    "poison_task",
    "lost_completion",
    "insufficient_memory",
    "cancellation",
    "control_during_outage",
    "artifact_unavailable_or_corrupt",
    "compile_oom",
    "package_index_outage",
    "cached_wasm_corrupt_or_missing",
    "compile_worker_killed",
    "compile_stampede",
    "malformed_result_block",
    "aggregate_input_lost",
    "aggregate_oom",
    "aggregate_worker_killed",
    "bucket_access_by_role",
    "worker_rollout_with_open_jobs",
    "node_loss",
    "flood",
)
INVARIANTS = (
    "no_job_lost",
    "no_job_doubled",
    "caps_hold",
    "outputs_per_attempt",
    "every_admitted_task_ran",
    "ckpt_loss_within_interval",
)
VERDICTS = ("pass", "fail", "not_reachable")
TOOLS = ("kubectl", "docker", "kill_at", "dsy_load", "http", "fixture")
OBSERVED_SOURCES = (
    "status_api",
    "events",
    "temporal",
    "prometheus",
    "kubernetes",
    "object_store",
    "broker",
    "process",
)

ID = r"^[a-z][a-z0-9_]*$"
ISSUE = r"^[0IRXENAC]\.[0-9]+$"
# A trigger names a state that was observed. Text that reads as a length of time is refused.
DURATION = re.compile(
    r"^\s*\d+(\.\d+)?\s*(ms|s|sec|secs|seconds?|m|min|mins|minutes?|h|hours?)\s*$", re.IGNORECASE
)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Injection(_Model):
    tool: Literal[TOOLS]
    target: str = Field(min_length=1)
    action: str = Field(min_length=1)


class Trigger(_Model):
    observe: Literal[OBSERVED_SOURCES]
    state: str = Field(min_length=1)


class ContractInput(_Model):
    kind: Literal["contract"]
    path: str = Field(pattern=r"^[^/].*")
    key: str = Field(min_length=1)


class EstimateInput(_Model):
    kind: Literal["estimate"]
    value: float = Field(gt=0)
    source: str = Field(min_length=1)


BoundInput = Annotated[ContractInput | EstimateInput, Field(discriminator="kind")]


class Bound(_Model):
    formula: str = Field(min_length=1)
    inputs: dict[str, BoundInput] = Field(min_length=1)


class Entry(_Model):
    id: str = Field(pattern=ID)
    scenario: Literal[SCENARIOS]
    issue: str = Field(pattern=ISSUE)
    injection: Injection
    trigger: Trigger
    expected: list[str] = Field(min_length=1)
    invariants: list[Literal[INVARIANTS]]
    bound: Bound
    promise: bool = False
    preset: Literal["ci", "soak"]
    tier: Literal["T1", "T2"]
    obs: bool
    test: str = Field(min_length=1)


class Catalogue(_Model):
    schema_: Literal["urn:dsy:schema:scenario:1.0"] = Field(alias="schema")
    entries: list[Entry] = Field(min_length=1)


class Durations(_Model):
    recovery_s: float | None = Field(ge=0)
    total_s: float = Field(ge=0)


class RecordInput(_Model):
    value: float = Field(gt=0)
    estimate: bool
    source: str = Field(min_length=1)


class RecordBound(_Model):
    value_s: float = Field(gt=0)
    inputs: dict[str, RecordInput] = Field(min_length=1)
    over: bool


class Record(_Model):
    id: str = Field(pattern=ID)
    expected: list[str] = Field(min_length=1)
    observed: list[str]
    verdict: Literal[VERDICTS]
    invariants: dict[Literal[INVARIANTS], bool]
    durations: Durations
    bound: RecordBound
    trace_url: str | None
    dashboard_url: str | None
    preset: Literal["ci", "soak"]
    host: str = Field(min_length=1)
    sha: str = Field(pattern=r"^[0-9a-f]{40}$")
    rehearsal: bool


FILES = {"catalogue": Catalogue, "record": Record}


def schema_path(name: str) -> str:
    return f"contracts/scenario/{name}.schema.json"
