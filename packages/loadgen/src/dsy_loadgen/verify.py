"""`reconcile --verify`: read the `summary.json` of a sample of the succeeded jobs and compare it
with the summary the scenario and the seeds of the run say it must hold.

A run is verified only when the run directory still describes it, when it is small enough that a
sample is a few reads, and when its jobs write a summary at all; each refusal is made before any
object is read.
"""

import hashlib
import json
import math
import random
from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from .models import SEED_MAX, RequestLine, Scenario
from .reconcile import Unit, Verifier

VERIFY_MAX_JOBS = 2_000
ObjectReader = Callable[[str], bytes]
TemplateHashes = Callable[[Scenario], list[str]]


class Refused(Exception):
    """A verification the run does not allow: exit 2 with `reason: <code>: <path>: <detail>`."""

    def __init__(self, code: str, path: str, detail: str):
        super().__init__(f"{code}: {path}: {detail}")
        self.code = code


def accepted_keys(lines) -> list[str]:
    keys = {e.key for e in lines if e.kind == "entry" and e.outcome in ("accepted", "duplicate")}
    return sorted(keys)


def check(
    lines, run_dir: Path, templates: TemplateHashes | None = None, *, per_job_summary: bool = True
) -> Scenario:
    """The scenario of the run, or the refusal that stops a verification before any read.
    `per_job_summary` is false for a check of the aggregate-only job, which reads no per-job
    summary."""
    accepted = len(accepted_keys(lines))
    if accepted > VERIFY_MAX_JOBS:
        raise Refused(
            "verify-above-scale", "ledger",
            f"{accepted} accepted jobs, results are read back for at most {VERIFY_MAX_JOBS}",
        )  # fmt: skip
    run = next((line for line in lines if line.kind == "run"), None)
    path = run_dir / "scenario.json"
    if run is None or not path.is_file():
        raise Refused(
            "scenario-changed", "scenario.json", "the run has no run line or scenario copy"
        )
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != run.scenario_sha256:
        raise Refused("scenario-changed", "scenario.json", "its hash is not the run line's")
    try:
        scenario = Scenario.model_validate_json(data)
    except ValidationError as error:
        raise Refused("scenario-changed", "scenario.json", str(error.errors()[0]["msg"])) from None
    if templates is not None and templates(scenario) != run.templates:
        raise Refused("scenario-changed", "templates", "a rebuilt template differs from the run's")
    by_shape = {shape.name: shape for shape in scenario.shapes}
    for tenant in scenario.tenants if per_job_summary else ():
        if by_shape[tenant.shape].aggregate in ("none", "aggregate_only"):
            raise Refused(
                "verify-without-aggregate", f"shapes.{tenant.shape}.aggregate",
                "the job writes no per-job summary.json to read back",
            )  # fmt: skip
    return scenario


def seed_of(scenario_seed: int, number: int) -> int:
    digest = hashlib.sha256(f"{scenario_seed}:{number}".encode()).digest()
    return int.from_bytes(digest[:8], "big") & SEED_MAX


def sample_of(keys: list[str], fraction: float, seed: int) -> frozenset[str]:
    """A seeded sample of `fraction` of the keys, at least one when the fraction is above 0."""
    if not keys or fraction <= 0:
        return frozenset()
    return frozenset(random.Random(seed).sample(keys, max(1, math.ceil(fraction * len(keys)))))


def shape_of(scenario: Scenario, tenant: str):
    name = next(t.shape for t in scenario.tenants if t.name == tenant)
    return next(s for s in scenario.shapes if s.name == name)


def inputs_for(scenario: Scenario, request: RequestLine, index: int) -> dict:
    """The simulate tasks of job `job_base + index` by task id, each over the seed of the job and
    the parameters of the shape, or None for the last `failing_chains` of them, which failed."""
    shape = shape_of(scenario, request.tenant)
    seed = seed_of(scenario.seed, request.job_base + index)
    params = {"workload": shape.workload or "echo", "seed": seed, "args": dict(shape.parameters)}
    first_failed = shape.chains - shape.failing_chains
    return {f"c{n}-sim": None if n >= first_failed else params for n in range(shape.chains)}


def expected_for(scenario: Scenario, request: RequestLine, index: int) -> dict:
    """The summary of the aggregate of job `job_base + index`."""
    from dsy_kernel.summary import expected_summary

    shape = shape_of(scenario, request.tenant)
    return expected_summary(shape.aggregate, {}, inputs_for(scenario, request, index))


class SummaryVerifier(Verifier):
    def __init__(self, scenario: Scenario, lines: list, fraction: float, read: ObjectReader):
        self.scenario, self.lines, self.read = scenario, lines, read
        self.sample = sample_of(accepted_keys(lines), fraction, scenario.seed)

    def _request(self, unit: Unit) -> tuple[RequestLine, int]:
        index = unit.entries[0].index
        request = next(
            r
            for r in self.lines
            if r.kind == "request" and r.batch_key == unit.batch_key and r.first_index <= index
        )
        return request, index

    def verdict(self, unit: Unit, job: dict) -> tuple[str, str | None]:
        from dsy_kernel.summary import difference

        references = job.get("results") or []
        seen: set[tuple[str, str]] = set()
        for reference in references:
            slot = (reference["producer"]["task"], reference["kind"])
            if slot in seen:
                return "duplicated", f"two {slot[1]} references for task {slot[0]}"
            seen.add(slot)
        summary = next((r for r in references if r["kind"] == "summary"), None)
        if summary is None:
            return "unexpected", "the job has no summary reference"
        data = self.read(summary["uri"])
        if hashlib.sha256(data).hexdigest() != summary["sha256"]:
            return "unexpected", f"{summary['uri']} does not hash to its reference"
        wrong = difference(expected_for(self.scenario, *self._request(unit)), json.loads(data))
        return ("completed", None) if wrong is None else ("unexpected", wrong)


def store_reader(endpoint: str) -> ObjectReader:
    """Reads an `s3://bucket/key` uri from the store at `endpoint` as the `export` identity."""
    from dsy_clusterkit import store_credentials
    from dsy_storecheck.s3 import client

    s3 = client(endpoint, store_credentials()["export"])

    def read(uri: str) -> bytes:
        bucket, _, key = uri.removeprefix("s3://").partition("/")
        return s3.get_object(Bucket=bucket, Key=key)["Body"].read()

    return read


def store_clock(endpoint: str) -> Callable[[str], float]:
    """The time, in seconds since the epoch, that the store at `endpoint` took the object of an
    `s3://bucket/key` uri."""
    from dsy_clusterkit import store_credentials
    from dsy_storecheck.s3 import client

    s3 = client(endpoint, store_credentials()["export"])

    def stored(uri: str) -> float:
        bucket, _, key = uri.removeprefix("s3://").partition("/")
        return s3.head_object(Bucket=bucket, Key=key)["LastModified"].timestamp()

    return stored
