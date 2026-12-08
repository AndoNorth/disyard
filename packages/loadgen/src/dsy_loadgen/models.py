"""The models of the load contract and the source of its generated schemas: the scenario file, the
ledger lines and the outputs of `summary`, `reconcile` and `calibrate`."""

from typing import Annotated, Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    RootModel,
    StrictBool,
    StrictInt,
    StrictStr,
    model_validator,
)

SCENARIO_SCHEMA = "urn:dsy:schema:load:1.0"
SEED_MAX = 2**53 - 1
ENTRIES_MAX = 100_000
CALLS_IN_FLIGHT_MAX = 2
BATCH_KEY_MAX = 200
IDS_INLINE_MAX = 1_000

NAME = "^[a-z][a-z0-9-]*$"
CODE = "^[A-Z][A-Z0-9_]*$"
SHA256 = "^[0-9a-f]{64}$"
UUID = "^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
TRACE_ID = "^[0-9a-f]{32}$"

Action = Literal["cancel", "terminate", "pause", "resume"]
Count = Annotated[StrictInt, Field(ge=0)]
Fraction = Annotated[float, Field(ge=0, le=1, strict=True)]
Seconds = Annotated[float, Field(ge=0, strict=True)]
Rate = Annotated[float, Field(gt=0, strict=True)]
Name = Annotated[StrictStr, Field(pattern=NAME, max_length=60)]
Sha256 = Annotated[StrictStr, Field(pattern=SHA256)]
Code = Annotated[StrictStr, Field(pattern=CODE)]
CallsInFlight = Annotated[StrictInt, Field(ge=1, le=CALLS_IN_FLIGHT_MAX)]
EntriesPerCall = Annotated[StrictInt, Field(ge=1, le=ENTRIES_MAX)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


# The scenario file.


class Tenant(_Model):
    name: StrictStr = Field(min_length=1, description="A tenant of the tenancy profile.")
    weight: Rate = Field(1.0, description="Its share of the jobs, relative to the other tenants.")
    priority_class: StrictStr = Field("standard", min_length=1)
    job_class: StrictStr = Field("short", min_length=1)
    shape: Name = Field(description="The name of one of the scenario's shapes.")


class Bundle(_Model):
    name: Name = Field("default", description="The source bundle, built by dsy_workloads.bundle.")
    variants: StrictInt = Field(1, ge=1, description="Distinct bundle variants V, one call each.")
    fault: Fraction = Field(
        0.0, description="The fraction of calls that use a bundle whose entry has no Run class."
    )


class Shape(_Model):
    name: Name
    chains: StrictInt = Field(1, ge=1)
    level: Literal[0, 1] = Field(
        0, description="0 is echo, 1 is cpu_burn, mem_hold, io_churn or paced_sim."
    )
    workload: Literal["cpu_burn", "mem_hold", "io_churn", "paced_sim"] | None = Field(
        None, description="The level 1 workload, absent at level 0."
    )
    aggregate: Literal["none", "digest_list", "summary_stats", "aggregate_only"] = "none"
    failing_chains: StrictInt = Field(0, ge=0)
    nominal_duration_s: Seconds | None = None
    checkpoint: StrictBool = False
    bundle: Bundle = Field(default_factory=Bundle)
    parameters: dict[str, Any] = Field(
        default_factory=dict, description="Per-job parameters through declared placeholders."
    )

    @model_validator(mode="after")
    def _by_level(self):
        if (self.level == 1) != (self.workload is not None):
            raise ValueError("a workload is given at level 1 and only there")
        if self.failing_chains and (self.aggregate == "none" or self.failing_chains > self.chains):
            raise ValueError("failing chains need an aggregate and at most as many as the chains")
        return self


class _Arrival(_Model):
    calls_in_flight: CallsInFlight = 1


class Burst(_Arrival):
    kind: Literal["burst"]


class Steady(_Arrival):
    kind: Literal["steady"]
    rate_per_s: Rate = Field(description="Calls per second.")
    entries_per_call: EntriesPerCall
    process: Literal["poisson", "fixed"] = "poisson"


class Ramp(_Arrival):
    kind: Literal["ramp"]
    from_rate_per_s: Rate
    to_rate_per_s: Rate
    duration_s: Rate
    entries_per_call: EntriesPerCall


class HoldDepth(_Arrival):
    kind: Literal["hold-depth"]
    k: StrictInt = Field(ge=1, description="The depth to hold at or above.")
    headroom: StrictInt | None = Field(
        None, ge=0, description="Entries allowed above K, by default 20 percent of K."
    )
    poll_s: Rate = 2.0
    max_call: EntriesPerCall = ENTRIES_MAX


Arrival = Annotated[Burst | Steady | Ramp | HoldDepth, Field(discriminator="kind")]


class Duplicates(_Model):
    resend: Fraction = Field(0.0, description="The fraction of earlier calls sent again unchanged.")
    conflict: Count = Field(0, description="Earlier keys sent again with other parameters.")


class Selector(_Model):
    """The job numbers start, start + every, ... below stop, or to the last job without a stop."""

    start: Count = 0
    stop: Count | None = None
    every: StrictInt = Field(1, ge=1)


class Control(_Model):
    at_s: Seconds = Field(description="The offset from the run start.")
    action: Action
    selector: Selector | None = Field(None, description="Absent on resume, required otherwise.")

    @model_validator(mode="after")
    def _selector(self):
        if (self.action == "resume") != (self.selector is None):
            raise ValueError("a selector is given on every action but resume, and not on resume")
        return self


class Point(_Model):
    name: Name
    rate_per_s: Rate | None = None
    entries_per_call: EntriesPerCall | None = None
    jobs: StrictInt | None = Field(None, ge=1)
    nominal_duration_s: Seconds | None = None
    variants: StrictInt | None = Field(None, ge=1)
    verify: Fraction | None = None


class Expect(_Model):
    reject: list[Code] = Field(default_factory=list, description="Reasons a rejection is expected.")
    terminal: list[StrictStr] = Field(
        default_factory=lambda: ["succeeded"], min_length=1, description="Expected end statuses."
    )


class Observer(_Model):
    mode: Literal["off", "auto"] = "auto"


class PrometheusObserver(Observer):
    wait_published: StrictBool = False
    wait_timeout_s: Rate = 600.0


class Observers(_Model):
    prometheus: PrometheusObserver = Field(default_factory=PrometheusObserver)
    grafana: Observer = Field(default_factory=Observer)


class Scenario(_Model):
    """A load scenario."""

    schema_: Literal["urn:dsy:schema:load:1.0"] = Field(alias="schema")
    name: Name
    seed: StrictInt = Field(ge=0, le=SEED_MAX)
    platform: StrictStr = Field("ci", min_length=1)
    tenants: list[Tenant] = Field(min_length=1)
    shapes: list[Shape] = Field(min_length=1)
    arrival: Arrival
    jobs: StrictInt = Field(ge=1)
    duplicates: Duplicates = Field(default_factory=Duplicates)
    controls: list[Control] = Field(default_factory=list)
    points: list[Point] = Field(default_factory=list)
    expect: Expect = Field(default_factory=Expect)
    verify: Fraction = 0.0
    observers: Observers = Field(default_factory=Observers)

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, populate_by_name=True)


# The ledger lines. Offsets are integer microseconds from the start of the run.


class _Line(_Model):
    ts: AwareDatetime = Field(description="RFC 3339, UTC.")
    run_id: StrictStr = Field(min_length=1)


class RunLine(_Line):
    kind: Literal["run"]
    scenario: Name
    scenario_sha256: Sha256
    templates: list[Sha256] = Field(description="The template sha256 of each call.")
    points: list[Name] = Field(default_factory=list)
    seed: StrictInt = Field(ge=0, le=SEED_MAX)
    git_sha: StrictStr | None = None
    api_contract: StrictInt = Field(ge=1, description="The version of contracts/api.")
    endpoint: StrictStr
    started: AwareDatetime


class RequestLine(_Line):
    kind: Literal["request"]
    call_id: StrictStr = Field(min_length=1)
    group: StrictStr = Field(min_length=1, description="The logical batch the call belongs to.")
    call_index: Count
    batch_key: StrictStr = Field(min_length=1, max_length=BATCH_KEY_MAX)
    tenant: StrictStr = Field(min_length=1)
    point: Name | None = None
    entries: EntriesPerCall
    first_index: Count
    last_index: Count
    job_base: Count = Field(description="The job number of index 0.")
    template_sha256: Sha256
    source_sha256: list[Sha256] = Field(default_factory=list)
    priority_class: StrictStr = Field(min_length=1)
    job_class: StrictStr = Field(min_length=1)
    planned_at: Count
    sent_at: Count
    batch_id: StrictStr | None = Field(None, pattern=UUID, description="Once the call knows it.")

    @model_validator(mode="after")
    def _span(self):
        if self.last_index < self.first_index:
            raise ValueError("last_index is below first_index")
        return self


class CallLine(_Line):
    kind: Literal["call"]
    call_id: StrictStr = Field(min_length=1)
    outcome: Literal["answered", "refused", "ended"]
    http_status: StrictInt | None = Field(None, ge=100, le=599, description="On refused.")
    reason: Code | None = Field(None, description="On refused, and the error-line code on ended.")

    @model_validator(mode="after")
    def _by_outcome(self):
        if (self.outcome == "refused") != (self.http_status is not None):
            raise ValueError("an HTTP status is given on refused and only there")
        if (self.outcome != "answered") != (self.reason is not None):
            raise ValueError("a reason is given on refused and ended, and not on answered")
        return self


class EntryLine(_Line):
    kind: Literal["entry"]
    call_id: StrictStr = Field(min_length=1)
    batch_key: StrictStr = Field(min_length=1, max_length=BATCH_KEY_MAX)
    index: Count
    key: StrictStr = Field(min_length=1)
    job_id: StrictStr | None = Field(None, pattern=UUID)
    outcome: Literal["accepted", "duplicate", "rejected"]
    reason: Code | None = Field(None, description="On rejected only.")
    status: StrictStr | None = Field(None, description="The existing status, on duplicate.")
    trace_id: StrictStr | None = Field(None, pattern=TRACE_ID)

    @model_validator(mode="after")
    def _by_outcome(self):
        if (self.outcome == "rejected") != (self.reason is not None):
            raise ValueError("a reason is given on rejected and only there")
        return self


class ControlCounts(_Model):
    applied: Count
    requested: Count
    noop: Count
    refused: Count


class ControlLine(_Line):
    kind: Literal["control"]
    action: Action
    batch_key: StrictStr | None = None
    job_id: StrictStr | None = Field(None, pattern=UUID)
    job_ids: list[Annotated[StrictStr, Field(pattern=UUID)]] | None = Field(
        None, max_length=IDS_INLINE_MAX, description="The sampled ids, up to 1,000."
    )
    ids_file: StrictStr | None = Field(
        None, pattern=r"^controls/[0-9]+\.ids$", description="Above 1,000, in the run directory."
    )
    ids_sha256: Sha256 | None = None
    counts: ControlCounts

    @model_validator(mode="after")
    def _one_target(self):
        targets = [self.batch_key, self.job_id, self.job_ids, self.ids_file]
        if sum(t is not None for t in targets) != 1:
            raise ValueError("exactly one of batch_key, job_id, job_ids and ids_file is given")
        if (self.ids_file is None) != (self.ids_sha256 is None):
            raise ValueError("ids_file and ids_sha256 go together")
        return self


class ObservationLine(_Line):
    kind: Literal["observation"]
    name: Literal["depth", "unpublished", "caps", "batch", "job"]
    value: Any = Field(None, description="The value read.")
    tenant: StrictStr | None = None
    batch_key: StrictStr | None = None
    job_id: StrictStr | None = Field(None, pattern=UUID)
    status: StrictStr | None = None
    created_at: AwareDatetime | None = None
    terminal_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _job(self):
        if self.name == "job" and (self.job_id is None or self.status is None):
            raise ValueError("a job observation names its job_id and status")
        return self


class NoteLine(_Line):
    kind: Literal["note"]
    text: StrictStr = Field(min_length=1)


class Ledger(RootModel):
    """One line of a ledger."""

    root: Annotated[
        RunLine | RequestLine | CallLine | EntryLine | ControlLine | ObservationLine | NoteLine,
        Field(discriminator="kind"),
    ]


# The outputs of summary, reconcile and calibrate.


class Distribution(_Model):
    count: Count
    p50: float | None = None
    p90: float | None = None
    p99: float | None = None
    max: float | None = None


class Header(_Model):
    scenario: Name
    scenario_sha256: Sha256
    seed: StrictInt
    git_sha: StrictStr | None = None
    api_contract: StrictInt
    endpoint: StrictStr
    started: AwareDatetime


class Summary(_Model):
    """The output of `dsy-load summary`, from the ledger alone."""

    run_id: StrictStr
    header: Header | None = Field(None, description="Absent when the ledger has no run line.")
    calls: Count
    entries: Count
    accepted: Count
    duplicate: Count
    rejected: Count
    rejected_by_reason: dict[Code, Count]
    submit_duration_s: Distribution
    entries_per_s: Distribution
    lag_s: Distribution = Field(description="sent_at - planned_at of each call.")
    job_latency_s: Distribution | None = Field(
        None, description="terminal_at - created_at over the jobs a job line shows terminal."
    )


class ReconcileCounts(_Model):
    completed: Count
    failed_expected: Count
    stopped_expected: Count
    paused_expected: Count
    rejected_expected: Count
    in_progress: Count
    stuck: Count
    unexpected: Count
    lost: Count
    duplicated: Count
    unknown: Count


ReconcileClass = Literal[
    "completed",
    "failed_expected",
    "stopped_expected",
    "paused_expected",
    "rejected_expected",
    "in_progress",
    "stuck",
    "unexpected",
    "lost",
    "duplicated",
    "unknown",
]


class NonClean(_Model):
    key: StrictStr
    reconcile_class: ReconcileClass = Field(alias="class")
    detail: StrictStr | None = None

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, populate_by_name=True)


class Reconcile(_Model):
    """The output of `dsy-load reconcile`."""

    run_id: StrictStr
    counts: ReconcileCounts
    oldest_in_progress_s: Seconds | None = None
    oldest_stuck_s: Seconds | None = None
    non_clean: list[NonClean]


class Sample(_Model):
    offered_per_s: Rate
    entries_per_s: Seconds
    calls_per_s: Seconds


class Ceiling(_Model):
    entries_per_s: Seconds
    calls_per_s: Seconds
    samples: Count
    series: list[Sample]
    depth_read_s: Seconds | None = Field(
        None, description="The time of one depth read, on the API."
    )


class Host(_Model):
    cpu_model: StrictStr
    cpu_count: StrictInt = Field(ge=1)


class Calibrate(_Model):
    """The output of `dsy-load calibrate`: the ceiling of the client."""

    run_id: StrictStr
    host: Host
    null: Ceiling = Field(description="Against the null server.")
    api: Ceiling | None = Field(None, description="Against the deployed API, with --api.")


FILES: dict[str, type[BaseModel]] = {
    "scenario": Scenario,
    "ledger": Ledger,
    "summary": Summary,
    "reconcile": Reconcile,
    "calibrate": Calibrate,
}


def schema_path(name: str) -> str:
    return f"contracts/load/{name}.schema.json"
