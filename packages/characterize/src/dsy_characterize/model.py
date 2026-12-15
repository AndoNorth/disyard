"""Typed model of the report formats of contracts/baseline.

contracts/baseline/report.schema.json and soak.schema.json are generated from these models by
`python -m dsy_characterize.gen`. The timetable has no model, so its schema is written by hand.
The rules between fields (the noise rule, the comparison rule, the direction of a bound) stay in
the contract's loader, which a writer runs on what it produced.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_serializer
from pydantic.json_schema import SkipJsonSchema

REPORT_SCHEMA = "urn:dsy:schema:baseline:report:1.0"
SOAK_SCHEMA = "urn:dsy:schema:baseline:soak:1.0"

Text = Annotated[str, Field(min_length=1)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Count = Annotated[int, Field(ge=0)]
Positive = Annotated[float, Field(gt=0)]
Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
Counts = Annotated[dict[str, Count], Field(min_length=1)]
Quantity = Annotated[float, Field(ge=0)]
RunId = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]{2,}$")]
Day = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
GitSha = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
HostClass = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]*$")]

# The name pattern of contracts/preset, so any preset file of deploy/presets can be characterized.
Preset = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]*$")]
Role = Literal["control-plane", "infra", "obs", "compile", "simulate", "aggregate"]
Kind = Literal["baseline", "failure", "rehearsal"]
Flag = Literal[
    "memory_pressure",
    "shared_daemon",
    "cpu_throttled",
    "cpu_oversubscribed",
    "single_run",
    "slots_drifted",
]
Signal = Literal[
    "throughput_stall",
    "memory_stall",
    "oom_killed",
    "disk_full",
    "timeout_storm",
    "deadline_exceeded",
]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Host(Strict):
    cpu_model: Text
    cores: Annotated[int, Field(ge=1)]
    ram_mib: Annotated[int, Field(ge=1)]
    kernel: Text
    wsl: bool


def host_class(host: Host) -> str:
    """The `host_class` of a host, such as `wsl-8c-20g`, with RAM in whole GiB. Reports, soak
    results and the rows of `baselines.md` are matched on it, so every writer calls this one."""
    return f"{'wsl' if host.wsl else 'linux'}-{host.cores}c-{round(host.ram_mib / 1024)}g"


class Allocatable(Strict):
    cpu_millis: Annotated[int, Field(ge=1)]
    memory_mib: Annotated[int, Field(ge=1)]


class Node(Strict):
    """The node shape of one role in the preset the run used; the limits are per node."""

    role: Role
    count: Annotated[int, Field(ge=1)]
    cpus: Positive
    memory_mib: Annotated[int, Field(ge=1)]


class Load(Strict):
    """What was offered: `fixed` rates or batch sizes that are the same on every cluster size,
    or `relative` ones scaled to the size of the cluster."""

    mode: Literal["fixed", "relative"]
    profile: Text
    hash: Sha256


class Config(Strict):
    slots: Counts
    caps: Counts
    quotas: Counts
    heartbeat_s: Positive
    checkpoint_interval_s: Positive


class ScenarioRef(Strict):
    hash: Sha256
    seeds: Annotated[list[Count], Field(min_length=1)]


class QuietCheck(Strict):
    passed: bool
    findings: list[Text]


class Header(Strict):
    run_id: RunId
    date: Day
    point: Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]*$")]
    git_sha: GitSha
    versions_hash: Sha256
    preset: Preset
    # Null only for the preset `harness`, which has no preset file.
    preset_hash: Sha256 | None
    nodes: list[Node]
    load: Load
    host: Host
    host_class: HostClass
    allocatable: Allocatable
    config: Config
    scenario: ScenarioRef
    cache_state: Literal["cold", "warm", "mixed"]
    quiet_check: QuietCheck
    rehearsal: bool


class Measurement(Strict):
    name: Name
    unit: Text
    n: Annotated[int, Field(ge=1)]
    warmup_discarded: Count
    min: float
    p50: float
    p90: float
    p99: float
    max: float
    mean: float
    stdev: Quantity
    query: Text


class Repeats(Strict):
    runs: Annotated[int, Field(ge=1)]
    median_run: Annotated[int, Field(ge=1)]
    spread_pct: Quantity
    noisy: bool


class Against(Strict):
    run_id: Annotated[str, Field(min_length=3)]
    point: Text
    kind: Kind
    preset: Preset
    host_class: Text
    nodes: list[Node]
    load: Load
    rehearsal: bool


class Delta(Strict):
    name: Name
    delta_pct: float


class Comparison(Strict):
    against: Against
    deltas: list[Delta]


class FirstLimit(Strict):
    component: Text
    signal: Signal


class Row(Strict):
    variant: Text
    result: Literal["completed", "stalled", "stopped", "aborted", "not_run"]
    jobs_per_s: Quantity | None
    peak_memory_mib: Quantity | None
    peak_disk_mib: Quantity | None
    first_limit: FirstLimit | None
    # The schema has no null reason, only an absent one.
    reason: SkipJsonSchema[None] | Text = None

    @model_serializer(mode="wrap")
    def _without_absent_reason(self, handler) -> dict[str, Any]:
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
    kind: Kind
    header: Header
    measurements: list[Measurement]
    repeats: Repeats
    flags: Annotated[list[Flag], Field(json_schema_extra={"uniqueItems": True})]
    comparison: Comparison | None
    rows: list[Row]
    invariants: Invariants

    def to_json_data(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)


class SoakHeader(Strict):
    run_id: RunId
    date: Day
    git_sha: GitSha
    preset: Preset
    host_class: HostClass
    rehearsal: bool
    duration_s: Positive


class Criterion(Strict):
    verdict: Literal["pass", "fail", "abort"]
    value: float | None
    bound: float
    source: Text
    triage: Literal["explained", "defect", "none"]


class CriterionMax(Criterion):
    direction: Literal["max"]


class CriterionMin(Criterion):
    direction: Literal["min"]


class Criteria(Strict):
    """C1 to C15, each with the direction the README's table gives it."""

    C1: CriterionMax
    C2: CriterionMax
    C3: CriterionMax
    C4: CriterionMax
    C5: CriterionMax
    C6: CriterionMax
    C7: CriterionMax
    C8: CriterionMax
    C9: CriterionMax
    C10: CriterionMax
    C11: CriterionMin
    C12: CriterionMin
    C13: CriterionMax
    C14: CriterionMax
    C15: CriterionMax


class Abort(Strict):
    cause: Literal["infrastructure", "none"]
    evidence: list[Text]


class SoakResult(Strict):
    schema_id: Literal["urn:dsy:schema:baseline:soak:1.0"] = Field(
        default=SOAK_SCHEMA, alias="schema"
    )
    header: SoakHeader
    criteria: Criteria
    abort: Abort

    def to_json_data(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)
