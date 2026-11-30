"""The fake dispatch and control API answers every route in the shapes of the API contract, refuses
what the contract refuses, and does what a test scripts it to do."""

import hashlib
import json
import threading
import time
from functools import cache
from pathlib import Path

import dsy_keys
import pytest
from dsy_dispatchapi.contract import routes
from dsy_dispatchapi.limits import Limits
from dsy_dispatchapi.models import ENTRY_LINE_MAX_BYTES
from dsy_loadgen.http import request, stream
from dsy_loadgen.testing import FakeApi
from dsy_loadgen.testing.fake_api import ROUTE_NAMES
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[3]
SCHEMAS = ROOT / "contracts/api/schemas"
TEMPLATE = {"schema": "urn:dsy:schema:job:1.0", "tasks": {}}
LINE_SCHEMAS = ("entry-answer", "summary-line", "error-line")
CONTROL_LINE_SCHEMAS = ("control-answer", "entry-error", "summary-line", "error-line")


@cache
def validator(name: str) -> Draft202012Validator:
    return Draft202012Validator(json.loads((SCHEMAS / f"{name}.schema.json").read_text()))


def assert_valid(name: str, document) -> None:
    errors = [error.message for error in validator(name).iter_errors(document)]
    assert not errors, f"{name}: {document}: {errors}"


def assert_line(document, names=LINE_SCHEMAS) -> str:
    """The one schema of the names that the line validates against."""
    matching = [name for name in names if validator(name).is_valid(document)]
    assert len(matching) == 1, f"{document} validates against {matching}"
    return matching[0]


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def line(document) -> bytes:
    return json.dumps(document).encode() + b"\n"


def header(batch_key: str, **fields) -> bytes:
    return line({"batch_key": batch_key, "template": TEMPLATE, **fields})


def entry(index: int, seed: int | None = None, **fields) -> bytes:
    return line(
        {"index": index, "seed": index if seed is None else seed, "parameters": {}, **fields}
    )


def entry_of_size(index: int, size: int) -> bytes:
    """An entry line whose JSON, without its newline, is `size` bytes."""
    document = {"index": index, "seed": index, "parameters": {"pad": ""}}
    pad = size - len(json.dumps(document))
    document["parameters"]["pad"] = "x" * pad
    text = json.dumps(document).encode()
    assert len(text) == size
    return text + b"\n"


@pytest.fixture
def api():
    with FakeApi() as fake:
        yield fake


def submit(
    api: FakeApi, batch_key: str, entries: list[bytes], tenant="acme", **fields
) -> list[dict]:
    url = f"{api.dispatch_url}/v1/tenants/{tenant}/batches"
    return stream(url, [header(batch_key, **fields), *entries])


def read(api: FakeApi, path: str, *, control=False, method="GET", body=None):
    base = api.control_url if control else api.dispatch_url
    return request(f"{base}/v1/tenants/acme/{path}", method, body)


def accepted_ids(answers: list[dict]) -> list[str]:
    return [a["job_id"] for a in answers if a.get("outcome") == "accepted"]


# The routes.


def sample_path(path: str) -> str:
    values = {"tenant": "acme", "kind": "source", "sha256": "0" * 64, "batch_key": "none"}
    values |= {"job_id": "00000000-0000-0000-0000-000000000000", "action": "cancel"}
    return path.format(**values)


def test_the_route_names_are_the_routes_of_the_contract():
    assert set(ROUTE_NAMES) == {(r.method, r.path) for r in routes().routes}


@pytest.mark.parametrize("route", routes().routes, ids=lambda r: f"{r.method} {r.path}")
def test_each_route_is_served_on_the_listeners_the_contract_names_and_on_no_other(api, route):
    for listener, base in (("dispatch-api", api.dispatch_url), ("control-api", api.control_url)):
        status, body = request(base + sample_path(route.path), route.method, b"{}")
        served = status != 404 or body.get("code") in {"JOB_NOT_FOUND", "BATCH_NOT_FOUND"}
        assert served == (listener in route.listeners), (listener, status, body)


def test_every_answer_line_of_a_submit_validates_against_its_schema(api):
    api.fail("submit", "DATABASE_UNAVAILABLE", after_entries=2)
    cut = submit(api, "cut", [entry(i) for i in range(3)])
    kinds = [
        assert_line(answer)
        for answer in submit(
            api,
            "all",
            [
                entry(0),
                entry(0),
                entry(1, priority_class="nosuch"),
                entry(2, job_class="nosuch"),
                line({"index": "x"}),
                b"not json\n",
                entry_of_size(3, ENTRY_LINE_MAX_BYTES + 1),
            ],
        )
    ]
    again = submit(api, "all", [entry(0), entry(5, seed=9)], priority_class="standard")
    conflict = submit(api, "all", [entry(0, seed=99)])
    assert kinds == ["entry-answer"] * 7 + ["summary-line"]
    assert [assert_line(answer) for answer in cut] == ["entry-answer"] * 2 + ["error-line"]
    assert [assert_line(answer) for answer in again + conflict] == (
        ["entry-answer"] * 2 + ["summary-line"] + ["entry-answer", "summary-line"]
    )


def test_every_read_and_control_answer_validates_against_its_schema(api):
    answers = submit(api, "b", [entry(i) for i in range(3)])
    ids = accepted_ids(answers)
    docs = {
        "batch-summary": read(api, "batches/b")[1],
        "job-page": read(api, "batches/b/jobs?limit=2")[1],
        "depth": read(api, "depth")[1],
        "job-status": read(api, f"jobs/{ids[0]}", control=True)[1],
        "control-answer": read(
            api, f"jobs/{ids[0]}/pause", control=True, method="POST", body=b"{}"
        )[1],
        "health": request(api.dispatch_url + "/healthz")[1],
        "error": read(api, "batches/none")[1],
    }
    for name, document in docs.items():
        assert_valid(name, document)
    lines = stream(f"{api.control_url}/v1/tenants/acme/batches/b/cancel", [b"{}"])
    assert {assert_line(item, CONTROL_LINE_SCHEMAS) for item in lines} == {
        "control-answer",
        "summary-line",
    }
    data = b"index bytes"
    uploaded = request(
        f"{api.dispatch_url}/v1/tenants/acme/objects/index/{sha256_of(data)}", "PUT", data
    )[1]
    assert_valid("object-answer", uploaded)


def test_a_refusal_before_the_answer_is_the_error_body(api):
    status, body = request(api.dispatch_url + "/v1/tenants/nobody/depth")
    assert (status, body["code"]) == (404, "UNKNOWN_TENANT")
    assert_valid("error", body)


# What the contract refuses.


def test_a_line_over_2048_bytes_is_entry_too_large_and_one_of_2048_is_not(api):
    answers = submit(api, "big", [entry_of_size(0, 2048), entry_of_size(1, 2049), entry(2)])
    assert [a.get("outcome") for a in answers[:3]] == ["accepted", "rejected", "accepted"]
    assert answers[1] == {"outcome": "rejected", "reason": "ENTRY_TOO_LARGE"}
    assert answers[-1]["summary"]["rejected"] == 1


def test_a_repeated_index_is_duplicate_index_and_makes_no_second_job(api):
    answers = submit(api, "idx", [entry(4), entry(4, seed=8), entry(5)])
    assert [a["outcome"] for a in answers[:3]] == ["accepted", "rejected", "accepted"]
    assert answers[1]["reason"] == "DUPLICATE_INDEX"
    assert answers[1]["index"] == 4
    assert read(api, "batches/idx")[1]["total"] == 2


def test_a_resent_key_is_duplicate_and_one_with_other_parameters_is_key_conflict(api):
    first = submit(api, "k", [entry(0), entry(1)])
    api.set_status("acme", first[0]["job_id"], "running")
    again = submit(api, "k", [entry(0), entry(1, seed=77)])
    assert again[0] == {
        "index": 0,
        "outcome": "duplicate",
        "job_id": first[0]["job_id"],
        "status": "running",
        "trace_id": first[0]["trace_id"],
    }
    assert again[1]["outcome"] == "rejected"
    assert again[1]["reason"] == "KEY_CONFLICT"
    assert again[1]["job_id"] == first[1]["job_id"]
    assert again[2]["summary"] == {
        **again[2]["summary"],
        "duplicate": 1,
        "rejected": 1,
        "accepted": 0,
    }


def test_an_entry_key_names_the_job_and_the_batch_key_the_default(api):
    answers = submit(api, "named", [entry(0, submission_key="mine"), entry(1)])
    assert answers[0]["job_id"] == dsy_keys.job_id("acme", "mine")
    assert answers[1]["job_id"] == dsy_keys.job_id("acme", "named/1")
    assert answers[2]["summary"]["batch_id"] == dsy_keys.batch_id("acme", "named")


def test_unknown_classes_are_rejected_per_entry(api):
    answers = submit(api, "c", [entry(0, priority_class="vip"), entry(1, job_class="huge")])
    assert [a["reason"] for a in answers[:2]] == ["UNKNOWN_PRIORITY_CLASS", "UNKNOWN_JOB_CLASS"]


def test_a_malformed_line_is_rejected_and_the_call_goes_on(api):
    answers = submit(api, "m", [b"{\n", entry(1)])
    assert [a.get("reason") or a.get("outcome") for a in answers[:2]] == [
        "MALFORMED_LINE",
        "accepted",
    ]


def test_a_bad_header_is_refused_with_its_status(api):
    status, body = request(f"{api.dispatch_url}/v1/tenants/acme/batches", "POST", b"nope\n")
    assert (status, body["code"]) == (400, "INVALID_HEADER")


def test_a_call_over_the_entry_limit_ends_with_an_error_line_after_the_entries():
    with FakeApi(limits=Limits(entries=3)) as small:
        answers = submit(small, "many", [entry(i) for i in range(5)])
    assert [a.get("outcome") for a in answers[:3]] == ["accepted"] * 3
    assert answers[3]["error"]["code"] == "TOO_MANY_ENTRIES"
    assert len(answers) == 4


def test_the_third_call_in_flight_of_a_tenant_is_too_many_calls():
    with FakeApi(chunk_delay_s=0.6) as slow:
        results = []

        def call(name):
            try:
                results.append(submit(slow, name, [entry(0)]))
            except Exception as error:  # noqa: BLE001
                results.append(str(error))

        threads = [threading.Thread(target=call, args=(f"t{n}",)) for n in range(3)]
        for thread in threads:
            thread.start()
            time.sleep(0.1)
        for thread in threads:
            thread.join()
    refused = [r for r in results if isinstance(r, str)]
    assert len(refused) == 1
    assert "TOO_MANY_CALLS" in refused[0]


# What a test scripts.


def test_a_scripted_failure_refuses_the_next_calls_of_a_route_with_its_status(api):
    api.fail("depth", "DATABASE_UNAVAILABLE", times=2)
    codes = [read(api, "depth")[0] for _ in range(3)]
    assert codes == [503, 503, 200]


def test_a_scripted_failure_of_every_call_never_ends(api):
    api.fail("job", "TEMPORAL_UNAVAILABLE", times=None)
    assert {read(api, "jobs/x", control=True)[0] for _ in range(4)} == {503}


def test_a_failure_after_entries_ends_the_call_with_an_error_line_and_keeps_the_answered(api):
    api.fail("submit", "STORE_UNAVAILABLE", after_entries=3)
    answers = submit(api, "f", [entry(i) for i in range(10)])
    assert [a.get("outcome") for a in answers[:3]] == ["accepted"] * 3
    assert answers[3]["error"]["code"] == "STORE_UNAVAILABLE"
    assert len(answers) == 4
    assert read(api, "batches/f")[1]["total"] == 3
    resent = submit(api, "f", [entry(i) for i in range(10)])
    assert [a["outcome"] for a in resent[:10]] == ["duplicate"] * 3 + ["accepted"] * 7


def test_a_dropped_connection_ends_with_the_answered_lines_and_no_error_line(api):
    api.fail("submit", drop=True, after_entries=2)
    answers = submit(api, "d", [entry(i) for i in range(5)])
    assert [a["outcome"] for a in answers] == ["accepted", "accepted"]


def test_a_failure_is_refused_for_a_code_the_route_cannot_answer(api):
    with pytest.raises(ValueError):
        api.fail("depth", "NO_SUCH_CODE")
    with pytest.raises(ValueError):
        api.fail("depth", "IDLE_TIMEOUT")
    with pytest.raises(ValueError):
        api.fail("depth", "DATABASE_UNAVAILABLE", after_entries=1)
    with pytest.raises(ValueError):
        api.fail("nosuch", "DATABASE_UNAVAILABLE")


def test_a_chunk_delay_holds_each_chunk_of_the_answer(api):
    api.chunk_delay_s = 0.15
    started = time.monotonic()
    submit(api, "slow", [entry(i) for i in range(2500)])
    assert time.monotonic() - started >= 3 * 0.15


def test_a_call_latency_holds_every_call(api):
    api.latency_s = 0.2
    started = time.monotonic()
    read(api, "depth")
    assert time.monotonic() - started >= 0.2


def test_the_depth_series_answers_in_order_and_then_the_last_for_ever(api):
    api.set_depth("acme", [{}, {"standard": {"short": 5}}, {"standard": {"short": 9}}])
    depths = [read(api, "depth")[1]["depth"] for _ in range(5)]
    assert depths == [{}, {"standard": {"short": 5}}] + [{"standard": {"short": 9}}] * 3


def test_the_depth_without_a_series_counts_the_jobs_at_accepted_by_class(api):
    answers = submit(api, "dp", [entry(0), entry(1, job_class="long"), entry(2)])
    api.set_status("acme", answers[2]["job_id"], "running")
    assert read(api, "depth")[1] == {"depth": {"standard": {"short": 1, "long": 1}}}


def test_a_status_scripted_per_job_advances_on_each_read_of_the_job(api):
    job = submit(api, "s", [entry(0), entry(1)])[0]["job_id"]
    api.script_status("acme", job, ["admitted", "running", "succeeded"])
    seen = [read(api, f"jobs/{job}", control=True)[1]["status"] for _ in range(5)]
    assert seen == ["accepted", "admitted", "running", "succeeded", "succeeded"]
    terminal = read(api, f"jobs/{job}", control=True)[1]
    assert terminal["terminal_at"] is not None
    assert read(api, "batches/s")[1]["counts"] == {"accepted": 1, "succeeded": 1}


def test_results_are_listed_on_the_job_and_read_from_the_store(api):
    job = submit(api, "r", [entry(0)])[0]["job_id"]
    api.set_status("acme", job, "succeeded", results={"sim": b'{"digest": 1}', "agg": b"2"})
    status = read(api, f"jobs/{job}", control=True)[1]
    assert [r["producer"]["task"] for r in status["results"]] == ["agg", "sim"]
    assert api.store.read_count == 0
    sim = next(r for r in status["results"] if r["producer"]["task"] == "sim")
    assert api.store.get(sim["uri"]) == b'{"digest": 1}'
    assert api.store.read_count == 1


def test_a_forgotten_job_is_not_found_and_leaves_its_batch_one_short(api):
    ids = accepted_ids(submit(api, "lost", [entry(0), entry(1)]))
    api.forget("acme", ids[0])
    assert read(api, f"jobs/{ids[0]}", control=True)[1]["code"] == "JOB_NOT_FOUND"
    assert read(api, "batches/lost")[1]["total"] == 1


def test_an_injected_job_is_one_more_in_the_batch(api):
    submit(api, "extra", [entry(0)])
    api.inject("acme", "extra", "foreign")
    assert read(api, "batches/extra")[1]["total"] == 2


def test_calls_are_counted_per_route_and_a_refused_call_counts(api):
    read(api, "depth")
    read(api, "depth")
    read(api, "batches/none")
    request(api.dispatch_url + "/v1/tenants/nobody/depth")
    request(api.dispatch_url + "/healthz")
    submit(api, "n", [entry(0)])
    assert dict(api.calls) == {"depth": 3, "batch": 1, "healthz": 1, "submit": 1}


def test_the_headers_of_the_calls_are_kept(api):
    submit(api, "h1", [entry(0)])
    submit(api, "h2", [entry(0)], priority_class="standard")
    assert [h.batch_key for h in api.headers] == ["h1", "h2"]


def test_readiness_is_scripted(api):
    api.ready = False
    assert request(api.dispatch_url + "/readyz") == (503, {"status": "not-ready"})
    api.ready = True
    assert request(api.dispatch_url + "/readyz") == (200, {"status": "ready"})


# The reads.


def test_the_pages_of_a_batch_hold_each_job_once_in_job_id_order(api):
    ids = accepted_ids(submit(api, "pg", [entry(i) for i in range(25)]))
    seen, after = [], None
    while True:
        query = "limit=10" + (f"&after={after}" if after else "")
        page = read(api, f"batches/pg/jobs?{query}")[1]
        seen += [j["job_id"] for j in page["jobs"]]
        after = page["next"]
        if after is None:
            break
    assert seen == sorted(ids)


def test_a_page_filters_by_status(api):
    ids = accepted_ids(submit(api, "flt", [entry(i) for i in range(4)]))
    api.set_status("acme", ids[1], "failed")
    page = read(api, "batches/flt/jobs?status=failed")[1]
    assert [j["job_id"] for j in page["jobs"]] == [ids[1]]
    assert page["next"] is None


@pytest.mark.parametrize(
    "query", ["limit=0", "limit=1001", "limit=x", "status=nosuch", "after=1", "x=1"]
)
def test_a_bad_page_query_is_invalid_query(api, query):
    submit(api, "q", [entry(0)])
    status, body = read(api, f"batches/q/jobs?{query}")
    assert (status, body["code"]) == (400, "INVALID_QUERY")


def test_an_unknown_batch_is_batch_not_found_on_both_reads(api):
    assert read(api, "batches/none")[1]["code"] == "BATCH_NOT_FOUND"
    assert read(api, "batches/none/jobs")[1]["code"] == "BATCH_NOT_FOUND"


# Control.


def control(api, job_id, action, body=b"{}"):
    return read(api, f"jobs/{job_id}/{action}", control=True, method="POST", body=body)


def test_control_of_a_job_that_never_started_moves_the_row(api):
    ids = accepted_ids(submit(api, "c", [entry(i) for i in range(3)]))
    cancel = control(api, ids[0], "cancel")[1]
    assert (cancel["outcome"], cancel["status"], cancel["control_seq"]) == (
        "applied",
        "cancelled",
        1,
    )
    assert control(api, ids[0], "cancel")[1]["outcome"] == "noop"
    paused = control(api, ids[1], "pause")[1]
    assert (paused["outcome"], paused["status"]) == ("applied", "paused")
    assert control(api, ids[1], "pause")[1]["outcome"] == "noop"
    resumed = control(api, ids[1], "resume")[1]
    assert (resumed["outcome"], resumed["status"]) == ("applied", "accepted")
    terminated = control(api, ids[2], "terminate")[1]
    assert terminated["status"] == "terminated"


def test_control_of_a_running_job_is_requested_and_shows_a_view(api):
    job = submit(api, "run", [entry(0)])[0]["job_id"]
    api.set_status("acme", job, "running")
    answer = control(api, job, "cancel")[1]
    assert (answer["outcome"], answer["status"], answer["view"]) == (
        "requested",
        "running",
        "cancelling",
    )
    assert control(api, job, "cancel")[1]["outcome"] == "noop"
    status, body = control(api, job, "pause")
    assert (status, body["code"]) == (409, "STOPPING")


@pytest.mark.parametrize(
    ("status", "action", "code"),
    [
        ("accepted", "resume", "NOT_PAUSED"),
        ("running", "resume", "NOT_PAUSED"),
        ("succeeded", "pause", "ALREADY_ENDED"),
        ("failed", "resume", "ALREADY_ENDED"),
        ("resume-pending", "pause", "RESUME_PENDING"),
    ],
)
def test_control_refuses_what_the_table_refuses(api, status, action, code):
    job = submit(api, "ref", [entry(0)])[0]["job_id"]
    api.set_status("acme", job, status)
    assert control(api, job, action)[1]["code"] == code


def test_control_of_an_ended_job_by_cancel_is_a_noop(api):
    job = submit(api, "end", [entry(0)])[0]["job_id"]
    api.set_status("acme", job, "succeeded")
    assert control(api, job, "cancel")[1]["outcome"] == "noop"


def test_a_template_is_for_a_resume_of_one_job_only(api):
    job = submit(api, "tpl", [entry(0)])[0]["job_id"]
    body = json.dumps({"template": TEMPLATE}).encode()
    assert control(api, job, "cancel", body)[1]["code"] == "TEMPLATE_NOT_ALLOWED"
    url = f"{api.control_url}/v1/tenants/acme/batches/tpl/cancel"
    assert request(url, "POST", body)[1]["code"] == "TEMPLATE_NOT_ALLOWED"


def test_an_unknown_action_and_an_unknown_job_have_their_answers(api):
    assert control(api, "00000000-0000-0000-0000-000000000000", "restart") == (404, {})
    assert (
        control(api, "00000000-0000-0000-0000-000000000000", "cancel")[1]["code"] == "JOB_NOT_FOUND"
    )


def test_a_batch_control_answers_one_line_per_job_in_job_id_order_and_a_summary(api):
    ids = accepted_ids(submit(api, "bc", [entry(i) for i in range(5)]))
    api.set_status("acme", ids[0], "succeeded")
    api.set_status("acme", ids[1], "running")
    url = f"{api.control_url}/v1/tenants/acme/batches/bc/pause"
    lines = stream(url, [b"{}"])
    assert [item.get("job_id") for item in lines[:-1]] == sorted(ids)
    assert lines[-1] == {"summary": {"applied": 3, "requested": 1, "noop": 0, "refused": 1}}
    refused = next(item for item in lines if item.get("code"))
    assert (refused["job_id"], refused["code"]) == (ids[0], "ALREADY_ENDED")


# Uploads.


def put(api, kind, sha, data):
    return request(f"{api.dispatch_url}/v1/tenants/acme/objects/{kind}/{sha}", "PUT", data)


def test_an_upload_is_created_once_and_then_present(api):
    data = b"one index object"
    sha = sha256_of(data)
    first, again = put(api, "index", sha, data), put(api, "index", sha, data)
    assert (first[0], first[1]["created"]) == (201, True)
    assert (again[0], again[1]["created"]) == (200, False)
    reference = first[1]["reference"]
    assert (reference["sha256"], reference["size"], reference["kind"]) == (sha, len(data), "index")
    assert api.store.get(reference["uri"]) == data


@pytest.mark.parametrize(
    ("kind", "sha", "code", "http"),
    [
        ("index", "0" * 64, "HASH_MISMATCH", 422),
        ("index", "xyz", "HASH_MISMATCH", 422),
        ("other", "0" * 64, "BAD_KIND", 400),
    ],
)
def test_a_bad_upload_is_refused_and_stores_nothing(api, kind, sha, code, http):
    status, body = put(api, kind, sha, b"bytes")
    assert (status, body["code"]) == (http, code)
    assert api.store.read_count == 0


# The null mode.


def test_the_null_mode_answers_accepted_and_keeps_nothing():
    with FakeApi(null=True) as null:
        entries = [entry(i) for i in range(3)]
        first = submit(null, "z", entries)
        again = submit(null, "z", entries)
        assert [a["outcome"] for a in again[:3]] == ["accepted"] * 3
        assert [a["job_id"] for a in first[:3]] == [
            dsy_keys.job_id("acme", f"z/{i}") for i in range(3)
        ]
        assert read(null, "batches/z")[1]["code"] == "BATCH_NOT_FOUND"
        assert first[3]["summary"]["accepted"] == 3


def test_the_null_mode_sustains_more_than_5000_entries_a_second_over_100000_entries(capsys):
    count = 100_000
    lines = [header("big")] + [entry(i) for i in range(count)]
    with FakeApi(null=True) as null:
        started = time.monotonic()
        answers = stream(f"{null.dispatch_url}/v1/tenants/acme/batches", lines)
        seconds = time.monotonic() - started
    rate = count / seconds
    with capsys.disabled():
        print(f"\nnull mode: {count} entries in {seconds:.2f} s, {rate:.0f} entries per second")
    assert answers[-1]["summary"]["accepted"] == count
    assert rate > 5_000
