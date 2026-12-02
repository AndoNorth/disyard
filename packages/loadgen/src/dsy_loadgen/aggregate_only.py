"""An aggregate-only job over the results of a run: the results of each finished job are read
back, listed in one index object, and a single aggregate task is submitted that reads the index.

The reads of the jobs are the limit of a large batch, so they run with a fixed number in flight,
below the API's cap per process, and their achieved rate is reported. A read the API refuses for
too many calls is read again after a backoff.
"""

import hashlib
import io
import json
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from urllib.parse import quote

import dsy_keys
from dsy_artifactclient.aggregate import INDEX_NAME, build_index
from dsy_artifactclient.keys import content_key, uri_of
from pydantic import ValidationError

from . import shapes, verify
from .client import BACKOFF_S
from .http import request, stream
from .models import RequestLine, Scenario
from .ports import Clock
from .reconcile import Reads
from .status import ApiError

READ_IN_FLIGHT = 12
AGG_TASK = "agg"
BATCH_SUFFIX = "agg"
PROJECTED_RESULTS = 100_000
SLOW_ESTIMATE_S = 30 * 60
TERMINAL = frozenset({"succeeded", "partial", "failed", "cancelled", "terminated"})


class AggregateError(Exception):
    """Something the aggregate job cannot be built or checked from."""


@dataclass(frozen=True)
class Rate:
    reads: int
    seconds: float

    @property
    def per_second(self) -> float:
        return self.reads / self.seconds if self.seconds > 0 else float("inf")

    def line(self) -> str:
        estimate = PROJECTED_RESULTS / self.per_second
        return (
            f"read {self.reads} jobs in {self.seconds:.2f} s with at most {READ_IN_FLIGHT} in "
            f"flight: {self.per_second:.1f} reads/s, so {PROJECTED_RESULTS} results take about "
            f"{estimate / 60:.1f} min"
            + (" (above 30 min: file the revisit issue)" if estimate > SLOW_ESTIMATE_S else "")
        )


def jobs_of(lines: Sequence, tenant: str | None) -> dict[str, tuple[RequestLine, int]]:
    """The accepted jobs of the ledger by job id, each with its request and index, for `tenant`
    or, when there is none, for the only tenant the ledger holds."""
    requests: dict[str, RequestLine] = {}
    for line in lines:
        if line.kind == "request":
            requests.setdefault(line.batch_key, line)
    found = {
        e.job_id: (requests[e.batch_key], e.index)
        for e in lines
        if e.kind == "entry" and e.outcome in ("accepted", "duplicate") and e.job_id
    }
    tenants = sorted({request.tenant for request, _ in found.values()})
    if tenant is None and len(tenants) > 1:
        raise AggregateError(f"the run has tenants {tenants}, so pass --tenant")
    tenant = tenant or (tenants[0] if tenants else None)
    return {j: v for j, v in found.items() if v[0].tenant == tenant}


def read_jobs(reads: Reads, tenant: str, job_ids: Sequence[str], clock: Clock) -> tuple[list, Rate]:
    """The job id, status and result references of each job, read `READ_IN_FLIGHT` at a time."""

    def one(job_id: str) -> tuple[str, str, list[dict]]:
        for pause in (*BACKOFF_S, None):
            try:
                job = reads.job(tenant, job_id)
                break
            except ApiError as error:
                if error.code != "TOO_MANY_CALLS" or pause is None:
                    raise
                clock.sleep(pause)
        if job is None:
            raise AggregateError(f"job {job_id} is not found")
        results = [r for r in job.get("results") or [] if r["kind"] == "result"]
        return job_id, job["status"], results

    start = clock.now()
    with ThreadPoolExecutor(READ_IN_FLIGHT) as pool:
        jobs = list(pool.map(one, job_ids))
    return jobs, Rate(len(jobs), clock.now() - start)


def index_entries(jobs: Sequence) -> list[dict]:
    """One entry per result, named `<job id>.<task>` so that ids never repeat across jobs, in
    ascending task id order. Every job must have succeeded."""
    unfinished = Counter(status for _, status, _ in jobs if status != "succeeded")
    if unfinished:
        raise AggregateError(f"every job must have succeeded first, found {dict(unfinished)}")
    entries = [
        {"task": f"{job_id}.{ref['producer']['task']}", "status": "succeeded", "reference": ref}
        for job_id, _, refs in jobs
        for ref in refs
    ]
    if not entries:
        raise AggregateError("the jobs hold no result")
    return sorted(entries, key=lambda e: e["task"])


def build(entries: list[dict], tenant: str, job_id: str) -> tuple[bytes, dict]:
    """The index object and the reference its upload must answer."""
    header = {"schema": "dsy.artifact.index/1", "job": job_id, "tenant": tenant,
              "task": AGG_TASK, "partial": "refuse"}  # fmt: skip
    out = io.BytesIO()
    try:
        build_index(entries, header, out)
    except (ValidationError, ValueError) as error:
        raise AggregateError(f"the index cannot be built: {error}") from error
    data = out.getvalue()
    sha256 = hashlib.sha256(data).hexdigest()
    reference = {
        "uri": uri_of("index", content_key("index", sha256)),
        "sha256": sha256,
        "size": len(data),
        "name": INDEX_NAME,
        "kind": "index",
    }
    return data, reference


def template(reference: dict, aggregation: str) -> dict:
    return {
        "schema": "urn:dsy:schema:job:1.0",
        "parameters": {},
        "tasks": {
            AGG_TASK: {
                "type": "aggregate",
                "cpu": shapes.AGG_CPU,
                "memory_mib": shapes.AGG_MEMORY_MIB,
                "run_timeout_s": shapes.AGG_TIMEOUT_S,
                "allow_partial": False,
                "params": {"aggregation": aggregation, "index": reference},
            }
        },
    }


def check_template(document: dict, profile) -> None:
    from dsy_jobcheck import validate

    report = validate(json.dumps(document).encode(), profile)
    if not report.ok:
        raise AggregateError(
            "the template is invalid: " + "; ".join(f"{i.code} {i.path}" for i in report.issues)
        )


def upload(base: str, tenant: str, data: bytes, reference: dict) -> None:
    url = f"{base}/v1/tenants/{quote(tenant)}/objects/index/{reference['sha256']}"
    status, answer = request(url, "PUT", data)
    if status not in (200, 201):
        raise AggregateError(f"the upload of the index answered {status}: {answer}")
    if answer.get("reference") != reference:
        raise AggregateError(f"the API holds {answer.get('reference')}, not {reference}")


def submit(base: str, tenant: str, key: str, document: dict, scenario: Scenario) -> dict:
    """Submits the job as a call of one entry, and returns the answer to that entry."""
    shape_tenant = next(t for t in scenario.tenants if t.name == tenant)
    header = {
        "batch_key": key,
        "template": document,
        "priority_class": shape_tenant.priority_class,
        "job_class": shape_tenant.job_class,
    }
    entry = {"index": 0, "seed": 0, "parameters": {}}
    lines = [(json.dumps(x, separators=(",", ":")) + "\n").encode() for x in (header, entry)]
    answers = stream(f"{base}/v1/tenants/{quote(tenant)}/batches", lines)
    answer = next((a for a in answers if "outcome" in a), None)
    if answer is None:
        raise AggregateError(f"the submit call was not answered: {answers}")
    if answer["outcome"] == "rejected":
        raise AggregateError(f"the aggregate job was rejected: {answer}")
    if answer["job_id"] != dsy_keys.job_id(tenant, f"{key}/0"):
        raise AggregateError(f"the API answered job {answer['job_id']}, not the computed one")
    return answer


def wait_for(
    reads: Reads, tenant: str, job_id: str, clock: Clock, poll_s: float, timeout_s: float
) -> dict:
    """The job once it is terminal."""
    deadline = clock.now() + timeout_s
    while True:
        job = reads.job(tenant, job_id)
        if job is None:
            raise AggregateError(f"job {job_id} is not found")
        if job["status"] in TERMINAL:
            return job
        if clock.now() >= deadline:
            raise AggregateError(f"job {job_id} is {job['status']} after {timeout_s:.0f} s")
        clock.sleep(poll_s)


def expected_summary(aggregation: str, scenario: Scenario, found: dict) -> dict:
    from dsy_kernel.summary import expected_summary as expected

    inputs = {
        f"{job_id}.{task}": params
        for job_id, (request_line, index) in found.items()
        for task, params in verify.inputs_for(scenario, request_line, index).items()
    }
    return expected(aggregation, {}, inputs)


def verdict(job: dict, expected: dict, read: Callable[[str], bytes]) -> str | None:
    """None when the summary of the job equals the expected one, else why not."""
    from dsy_kernel.summary import difference

    if job["status"] != "succeeded":
        return f"the aggregate job ended {job['status']}"
    summary = next((r for r in job.get("results") or [] if r["kind"] == "summary"), None)
    if summary is None:
        return "the aggregate job has no summary reference"
    data = read(summary["uri"])
    if hashlib.sha256(data).hexdigest() != summary["sha256"]:
        return f"{summary['uri']} does not hash to its reference"
    return difference(expected, json.loads(data))
