"""One set of assertions about the dispatch and control API, run against the fake by default and,
with `-m cluster` and DSY_LOAD_API set to `<dispatch host:port>,<control host:port>`, against the
deployed API, so the fake answers as the API does.

Every answer is parsed by the model of its route, so a shape the API contract does not allow
fails on either target. The real target makes jobs on a live cluster, a handful of echo jobs for
each test, and cancels none that it does not need to.
"""

import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from typing import Any, get_args

import dsy_keys
import pytest
from dsy_dispatchapi.models import BODIES, ENTRY_LINE_MAX_BYTES, Status
from dsy_loadgen.http import request, stream
from dsy_loadgen.testing import FakeApi

TENANT = "acme"
ENV = "DSY_LOAD_API"
UUID_ZERO = "00000000-0000-0000-0000-000000000000"
ANSWER_LINES = ("entry-answer", "summary-line", "error-line")
CONTROL_LINES = ("control-answer", "entry-error", "summary-line", "error-line")


@dataclass
class Target:
    dispatch: str
    control: str
    template: dict[str, Any]
    fake: FakeApi | None = None

    def get(self, base: str, path: str, method="GET", body: bytes | None = None):
        return request(f"{base}/v1/tenants/{TENANT}/{path}", method, body)

    def read(self, path: str):
        return self.get(self.dispatch, path)

    def job(self, job_id: str):
        return self.get(self.control, f"jobs/{job_id}")

    def act(self, job_id: str, action: str, body: dict | None = None):
        return self.get(
            self.control, f"jobs/{job_id}/{action}", "POST", json.dumps(body or {}).encode()
        )

    def submit(self, batch_key: str, entries: list[dict | bytes], **header):
        lines = [
            json.dumps({"batch_key": batch_key, "template": self.template, **header}).encode()
            + b"\n"
        ]
        lines += [e if isinstance(e, bytes) else json.dumps(e).encode() + b"\n" for e in entries]
        return stream(f"{self.dispatch}/v1/tenants/{TENANT}/batches", lines)


def entry(index: int, seed: int | None = None, **fields) -> dict:
    return {"index": index, "seed": index if seed is None else seed, "parameters": {}, **fields}


def batch_key(name: str) -> str:
    return f"conformance-{name}-{uuid.uuid4().hex[:10]}"


def parsed(name: str, document):
    """The document as the model of the name, which raises when the contract does not allow it."""
    return BODIES[name].model_validate(document)


def line_model(document, names=ANSWER_LINES) -> str:
    matching = []
    for name in names:
        try:
            parsed(name, document)
        except ValueError:
            continue
        matching.append(name)
    assert len(matching) == 1, f"{document} is a line of {matching}"
    return matching[0]


def real_template(dispatch: str) -> dict:
    """A template of one echo job over a source bundle that the deployed API has stored."""
    from dsy_acceptance.clients.api import Api, template
    from dsy_workflow.harness import echo_params, source_bundle

    api = Api(dispatch, dispatch, TENANT)
    return template(api.upload_source(source_bundle("conformance")), echo_params())


@pytest.fixture(params=["fake", pytest.param("cluster", marks=pytest.mark.cluster)])
def target(request):
    if request.param == "fake":
        with FakeApi() as fake:
            yield Target(
                fake.dispatch_url,
                fake.control_url,
                {"schema": "urn:dsy:schema:job:1.0", "tasks": {}},
                fake,
            )
        return
    if not (named := os.environ.get(ENV)):
        pytest.skip(f"{ENV} names no dispatch and control endpoint")
    dispatch, control = (f"http://{endpoint}" for endpoint in named.split(","))
    yield Target(dispatch, control, real_template(dispatch))


def ids_of(answers: list[dict]) -> list[str]:
    return [a["job_id"] for a in answers if a.get("outcome") == "accepted"]


# Probes.


@pytest.mark.parametrize("probe", ["healthz", "readyz"])
def test_each_listener_answers_its_probes(target, probe):
    for base in (target.dispatch, target.control):
        status, body = request(f"{base}/{probe}")
        assert status == 200
        parsed("health", body)


def test_a_route_is_served_on_its_own_listener_only(target):
    assert target.get(target.dispatch, f"jobs/{UUID_ZERO}")[0] == 404
    assert target.get(target.dispatch, f"jobs/{UUID_ZERO}")[1] == {}
    assert target.get(target.control, "depth")[1] == {}


def test_a_tenant_outside_the_profile_is_refused_before_anything_is_read(target):
    for base, path in ((target.dispatch, "depth"), (target.control, f"jobs/{UUID_ZERO}")):
        status, body = request(f"{base}/v1/tenants/nobody/{path}")
        assert (status, parsed("error", body).code) == (404, "UNKNOWN_TENANT")


# Uploads.


def test_an_index_object_is_created_once_and_then_present(target):
    data = f"conformance {uuid.uuid4()}".encode()
    url = f"{target.dispatch}/v1/tenants/{TENANT}/objects/index/{hashlib.sha256(data).hexdigest()}"
    first, again = request(url, "PUT", data), request(url, "PUT", data)
    assert (first[0], parsed("object-answer", first[1]).created) == (201, True)
    assert (again[0], parsed("object-answer", again[1]).created) == (200, False)
    reference = parsed("object-answer", first[1]).reference
    assert (reference.sha256, reference.size, reference.kind) == (
        hashlib.sha256(data).hexdigest(),
        len(data),
        "index",
    )


@pytest.mark.parametrize(
    ("kind", "code", "http"), [("index", "HASH_MISMATCH", 422), ("other", "BAD_KIND", 400)]
)
def test_a_bad_upload_is_refused_with_its_status(target, kind, code, http):
    status, body = request(
        f"{target.dispatch}/v1/tenants/{TENANT}/objects/{kind}/{'0' * 64}", "PUT", b"x"
    )
    assert (status, parsed("error", body).code) == (http, code)


# Submit.


def test_a_batch_is_answered_line_by_line_in_request_order_with_the_ids_the_formula_gives(target):
    key = batch_key("ids")
    answers = target.submit(key, [entry(i) for i in range(3)])
    assert [line_model(a) for a in answers] == ["entry-answer"] * 3 + ["summary-line"]
    assert [(a["index"], a["outcome"]) for a in answers[:3]] == [
        (0, "accepted"),
        (1, "accepted"),
        (2, "accepted"),
    ]
    assert [a["job_id"] for a in answers[:3]] == [
        dsy_keys.job_id(TENANT, f"{key}/{i}") for i in range(3)
    ]
    summary = parsed("summary-line", answers[3]).summary
    assert (summary.accepted, summary.duplicate, summary.rejected) == (3, 0, 0)
    assert summary.batch_id == dsy_keys.batch_id(TENANT, key)


def test_an_entry_key_names_the_job(target):
    key = batch_key("named")
    answers = target.submit(key, [entry(0, submission_key=f"{key}-mine")])
    assert answers[0]["job_id"] == dsy_keys.job_id(TENANT, f"{key}-mine")


def test_a_resent_key_is_duplicate_and_one_with_another_seed_is_key_conflict(target):
    key = batch_key("resend")
    first = target.submit(key, [entry(0), entry(1)])
    again = target.submit(key, [entry(0), entry(1, seed=987_654)])
    assert again[0]["outcome"] == "duplicate"
    assert again[0]["job_id"] == first[0]["job_id"]
    assert again[0]["status"] in get_args(Status)
    assert again[0]["trace_id"] == first[0]["trace_id"]
    assert (again[1]["outcome"], again[1]["reason"]) == ("rejected", "KEY_CONFLICT")
    assert again[1]["job_id"] == first[1]["job_id"]
    summary = parsed("summary-line", again[2]).summary
    assert (summary.accepted, summary.duplicate, summary.rejected) == (0, 1, 1)


def entry_of_size(index: int, size: int) -> bytes:
    document = {"index": index, "seed": index, "parameters": {"pad": ""}}
    document["parameters"]["pad"] = "x" * (size - len(json.dumps(document)))
    return json.dumps(document).encode() + b"\n"


def test_a_line_over_2048_bytes_is_entry_too_large_and_the_call_goes_on(target):
    answers = target.submit(
        batch_key("big"), [entry_of_size(0, ENTRY_LINE_MAX_BYTES + 1), entry(1)]
    )
    assert answers[0] == {"outcome": "rejected", "reason": "ENTRY_TOO_LARGE"}
    assert answers[1]["outcome"] == "accepted"
    assert parsed("summary-line", answers[2]).summary.rejected == 1


def test_a_repeated_index_is_duplicate_index_and_makes_no_second_job(target):
    key = batch_key("index")
    answers = target.submit(key, [entry(4), entry(4, seed=8), entry(5)])
    assert [a["outcome"] for a in answers[:3]] == ["accepted", "rejected", "accepted"]
    assert (answers[1]["reason"], answers[1]["index"]) == ("DUPLICATE_INDEX", 4)
    assert parsed("batch-summary", target.read(f"batches/{key}")[1]).total == 2


def test_an_unknown_priority_class_is_rejected_for_its_entry_only(target):
    answers = target.submit(
        batch_key("class"), [entry(0, priority_class="no-such-class"), entry(1)]
    )
    assert (answers[0]["outcome"], answers[0]["reason"]) == ("rejected", "UNKNOWN_PRIORITY_CLASS")
    assert answers[1]["outcome"] == "accepted"


def test_a_malformed_line_is_rejected_and_the_call_goes_on(target):
    answers = target.submit(batch_key("line"), [b"{\n", entry(1)])
    assert (answers[0]["outcome"], answers[0]["reason"]) == ("rejected", "MALFORMED_LINE")
    assert answers[1]["outcome"] == "accepted"


def test_a_header_that_is_not_json_refuses_the_call(target):
    status, body = request(f"{target.dispatch}/v1/tenants/{TENANT}/batches", "POST", b"nope\n")
    assert (status, parsed("error", body).code) == (400, "INVALID_HEADER")


# Reads.


def test_a_batch_read_counts_its_jobs_and_an_unknown_batch_is_not_found(target):
    key = batch_key("read")
    ids = ids_of(target.submit(key, [entry(i) for i in range(4)]))
    summary = parsed("batch-summary", target.read(f"batches/{key}")[1])
    assert (summary.total, sum(summary.counts.values())) == (4, 4)
    assert summary.batch_id == dsy_keys.batch_id(TENANT, key)
    assert len(ids) == 4
    status, body = target.read(f"batches/{batch_key('none')}")
    assert (status, parsed("error", body).code) == (404, "BATCH_NOT_FOUND")


def test_the_pages_of_a_batch_hold_each_job_once_in_job_id_order(target):
    key = batch_key("pages")
    ids = ids_of(target.submit(key, [entry(i) for i in range(5)]))
    seen, after = [], None
    for _ in range(10):
        status, body = target.read(
            f"batches/{key}/jobs?limit=2" + (f"&after={after}" if after else "")
        )
        page = parsed("job-page", body)
        assert status == 200 and len(page.jobs) <= 2
        seen += [job.job_id for job in page.jobs]
        if (after := page.next) is None:
            break
    assert seen == sorted(ids)


@pytest.mark.parametrize("query", ["limit=0", "limit=1001", "status=nosuch", "after=1", "bogus=1"])
def test_a_bad_page_query_is_invalid_query(target, query):
    key = batch_key("query")
    target.submit(key, [entry(0)])
    status, body = target.read(f"batches/{key}/jobs?{query}")
    assert (status, parsed("error", body).code) == (400, "INVALID_QUERY")


def test_the_depth_is_rows_by_priority_class_then_job_class(target):
    status, body = target.read("depth")
    assert status == 200
    depth = parsed("depth", body).depth
    assert all(isinstance(count, int) for row in depth.values() for count in row.values())


def test_a_job_read_carries_the_row_and_an_unknown_job_is_not_found(target):
    key = batch_key("job")
    job_id = ids_of(target.submit(key, [entry(0)]))[0]
    status, body = target.job(job_id)
    job = parsed("job-status", body)
    assert status == 200
    assert (job.job_id, job.tenant, job.submission_key) == (job_id, TENANT, f"{key}/0")
    assert job.batch_id == dsy_keys.batch_id(TENANT, key)
    assert (job.priority_class, job.job_class) == ("standard", "short")
    status, body = target.job(UUID_ZERO)
    assert (status, parsed("error", body).code) == (404, "JOB_NOT_FOUND")


# Control.


def test_a_cancel_of_one_job_is_applied_or_requested_and_then_a_noop_or_ended(target):
    job_id = ids_of(target.submit(batch_key("cancel"), [entry(0)]))[0]
    status, body = target.act(job_id, "cancel", {"reason": "conformance"})
    answer = parsed("control-answer", body)
    assert (status, answer.job_id, answer.action) == (200, job_id, "cancel")
    assert answer.outcome in ("applied", "requested")
    assert answer.control_seq >= 1
    status, body = target.act(job_id, "cancel")
    assert (status, parsed("control-answer", body).outcome) == (200, "noop")


def test_a_resume_of_a_job_that_is_not_paused_is_refused(target):
    job_id = ids_of(target.submit(batch_key("resume"), [entry(0)]))[0]
    status, body = target.act(job_id, "resume")
    assert (status, parsed("error", body).code) in {(409, "NOT_PAUSED"), (409, "ALREADY_ENDED")}


def test_a_template_with_a_cancel_is_refused(target):
    job_id = ids_of(target.submit(batch_key("template"), [entry(0)]))[0]
    status, body = target.act(job_id, "cancel", {"template": target.template})
    assert (status, parsed("error", body).code) == (400, "TEMPLATE_NOT_ALLOWED")


def test_control_of_an_unknown_job_is_not_found_and_an_unknown_action_is_no_route(target):
    status, body = target.act(UUID_ZERO, "cancel")
    assert (status, parsed("error", body).code) == (404, "JOB_NOT_FOUND")
    assert target.act(UUID_ZERO, "restart") == (404, {})


def test_a_batch_cancel_answers_a_line_per_job_then_a_summary_that_counts_them(target):
    key = batch_key("bcancel")
    ids = ids_of(target.submit(key, [entry(i) for i in range(3)]))
    lines = stream(f"{target.control}/v1/tenants/{TENANT}/batches/{key}/cancel", [b"{}"])
    assert {line_model(item, CONTROL_LINES) for item in lines[:-1]} <= {
        "control-answer",
        "entry-error",
    }
    assert {item["job_id"] for item in lines[:-1]} == set(ids)
    summary = parsed("summary-line", lines[-1]).summary
    assert summary.applied + summary.requested + summary.noop + summary.refused == 3
