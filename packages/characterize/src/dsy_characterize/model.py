"""Typed model of the report formats of contracts/baseline.

The schemas are hand-written and the model is hand-written beside them, so a test reads every
valid report and soak vector through the model and back and fails when either side drifts.
The rules between fields (the noise rule, the comparison rule, the direction of a bound) stay in
the contract's loader, which a writer runs on what it produced.
"""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_serializer

REPORT_SCHEMA = "urn:dsy:schema:baseline:report:1.0"
SOAK_SCHEMA = "urn:dsy:schema:baseline:soak:1.0"

Preset = Literal["ci", "soak"]
Flag = Literal[
    "memory_pressure",
    "shared_daemon",
    "cpu_throttled",
    "cpu_oversubscribed",
    "single_run",
    "slots_drifted",
]
Signal = Literal["throughput_stall", "memory_stall", "oom_killed", "disk_full", "timeout_storm"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Host(Strict):
    cpu_model: str
    cores: int
    ram_mib: int
    kernel: str
    wsl: bool


class Allocatable(Strict):
    cpu_millis: int
    memory_mib: int


class Config(Strict):
    slots: dict[str, int]
    caps: dict[str, int]
    quotas: dict[str, int]
    heartbeat_s: float
    checkpoint_interval_s: float


class ScenarioRef(Strict):
    hash: str
    seeds: list[int]


class QuietCheck(Strict):
    passed: bool
    findings: list[str]


class Header(Strict):
    run_id: str
    date: str
    point: str
    git_sha: str
    versions_hash: str
    preset: Preset
    host: Host
    host_class: str
    allocatable: Allocatable
    config: Config
    scenario: ScenarioRef
    cache_state: Literal["cold", "warm", "mixed"]
    quiet_check: QuietCheck
    rehearsal: bool


class Measurement(Strict):
    name: str
    unit: str
    n: int
    warmup_discarded: int
    min: float
    p50: float
    p90: float
    p99: float
    max: float
    mean: float
    stdev: float
    query: str


class Repeats(Strict):
    runs: int
    median_run: int
    spread_pct: float
    noisy: bool


class Against(Strict):
    run_id: str
    point: str
    kind: Literal["baseline", "failure", "rehearsal"]
    preset: Preset
    host_class: str
    rehearsal: bool


class Delta(Strict):
    name: str
    delta_pct: float


class Comparison(Strict):
    against: Against
    deltas: list[Delta]


class FirstLimit(Strict):
    component: str
    signal: Signal


class Row(Strict):
    variant: str
    result: Literal["completed", "stalled", "stopped", "aborted", "not_run"]
    jobs_per_s: float | None
    peak_memory_mib: float | None
    peak_disk_mib: float | None
    first_limit: FirstLimit | None
    reason: str | None = None

    @model_serializer(mode="wrap")
    def _without_absent_reason(self, handler) -> dict[str, Any]:
        # The schema has no null reason, only an absent one.
        out = handler(self)
        if out.get("reason") is None:
            out.pop("reason", None)
        return out


class Invariants(Strict):
    no_job_lost: bool
    no_job_doubled: bool
    caps_hold: bool


class Report(Strict):
    schema_id: Literal["urn:dsy:schema:baseline:report:1.0"] = Field(
        default=REPORT_SCHEMA, alias="schema"
    )
    kind: Literal["baseline", "failure", "rehearsal"]
    header: Header
    measurements: list[Measurement]
    repeats: Repeats
    flags: list[Flag]
    comparison: Comparison | None
    rows: list[Row]
    invariants: Invariants

    def to_json_data(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)


class SoakHeader(Strict):
    run_id: str
    date: str
    git_sha: str
    preset: Preset
    host_class: str
    rehearsal: bool
    duration_s: float


class Criterion(Strict):
    verdict: Literal["pass", "fail", "abort"]
    value: float | None
    bound: float
    direction: Literal["max", "min"]
    source: str
    triage: Literal["explained", "defect", "none"]


class Abort(Strict):
    cause: Literal["infrastructure", "none"]
    evidence: list[str]


class SoakResult(Strict):
    schema_id: Literal["urn:dsy:schema:baseline:soak:1.0"] = Field(
        default=SOAK_SCHEMA, alias="schema"
    )
    header: SoakHeader
    criteria: dict[str, Criterion]
    abort: Abort

    def to_json_data(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)
