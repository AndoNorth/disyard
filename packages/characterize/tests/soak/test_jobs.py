"""Intent: the pause adapter (Jobs over the control API, the class gauges and the load ledgers)
answers the three questions `run_pause` asks, against fakes of those surfaces: what state the long
job is in and whether it holds a slot, what the patched resume answered, and which jobs of its class
went ahead of it. A resume with the committed patch template first uploads the bundle the template
names, since the API refuses a template whose source it does not hold."""

import json
from collections import Counter

import pytest
from dsy_characterize.soak import jobs as jb
from dsy_characterize.soak import patch
from dsy_characterize.soak import pause as ps
from dsy_loadgen.control import Controller, Outcome
from dsy_loadgen.http import stream
from dsy_loadgen.ledger import LedgerWriter, RunDir
from dsy_loadgen.models import CallLine, EntryLine, RequestLine
from dsy_loadgen.reconcile import Reads
from dsy_loadgen.testing import FakeApi

LONG_ID = "11111111-1111-4111-8111-111111111111"
LATER_ID = "22222222-2222-4222-8222-222222222222"
OTHER_ID = "33333333-3333-4333-8333-333333333333"
SHA = "a" * 64
EPOCH = 1_800_000_000.0
TEMPLATE = {"tasks": {"sim": {"bundle": "patched"}}}


def iso(offset_s: float) -> str:
    from datetime import UTC, datetime

    return datetime.fromtimestamp(EPOCH + offset_s, UTC).isoformat()


def write_ledger(root, run_id, tenant, job_ids):
    directory = RunDir(run_id, root).create()
    stamp = iso(0)
    with LedgerWriter.open(directory.ledger) as writer:
        writer.append(
            RequestLine(
                kind="request", ts=stamp, run_id=run_id, call_id="c1", group="g", call_index=0,
                batch_key="b1", tenant=tenant, entries=len(job_ids), first_index=0,
                last_index=len(job_ids) - 1, job_base=0, template_sha256=SHA,
                priority_class="standard", job_class="long", planned_at=0, sent_at=0,
            )
        )  # fmt: skip
        writer.append(
            CallLine(kind="call", ts=stamp, run_id=run_id, call_id="c1", outcome="answered")
        )
        for index, job_id in enumerate(job_ids):
            writer.append(
                EntryLine(
                    kind="entry", ts=stamp, run_id=run_id, call_id="c1", batch_key="b1",
                    index=index, key=f"k{index}", job_id=job_id, outcome="accepted",
                )
            )  # fmt: skip


class FakeReads:
    def __init__(self, jobs):
        self.jobs = jobs

    def job(self, tenant, job_id):
        return self.jobs.get(job_id)


class FakeController:
    def __init__(self, counts=None, refusals=None):
        self.counts, self.refusals, self.sent = counts or {"requested": 1}, refusals or {}, []

    def resume_patched(self, tenant, job_ids, template):
        self.sent.append((tenant, list(job_ids), template))
        return Outcome(Counter(self.counts), Counter(self.refusals))


class Prometheus:
    """Answers each gauge query by its metric name; an unknown query has no series."""

    def __init__(self, **values):
        self.values, self.queries = values, []

    def __call__(self, expr):
        self.queries.append(expr)
        for name, value in self.values.items():
            if name in expr:
                if isinstance(value, dict):
                    # A counter read at instants: the value of the `@` time the query names. One
                    # sample is enough, and a counter with no sample before the span is zero.
                    value = next((v for t, v in value.items() if f"@ {t:.0f}" in expr), 0)
                return [{"metric": {}, "value": [0, str(value)]}]
        return []


def status(state, created=0, updated=0):
    return {
        "job_id": LONG_ID, "status": state, "job_class": "long",
        "created_at": iso(created), "updated_at": iso(updated),
    }  # fmt: skip


def adapter(tmp_path, reads, prometheus, controller=None):
    write_ledger(tmp_path, "soak-long-60h", "long", [LONG_ID])
    write_ledger(tmp_path, "soak-long-30m", "long", [LATER_ID, OTHER_ID])
    return jb.ControlJobs(
        lambda: jb.find_long_job("soak-long-60h", tmp_path),
        TEMPLATE,
        controller or FakeController(),
        FakeReads(reads),
        prometheus,
        EPOCH,
        ["soak-long-60h", "soak-long-30m"],
        tmp_path,
    )


def test_the_long_job_is_the_one_accepted_job_of_its_ledger(tmp_path):
    write_ledger(tmp_path, "soak-long-60h", "long", [LONG_ID])
    assert jb.find_long_job("soak-long-60h", tmp_path) == jb.LongJob(LONG_ID, "long")


def test_a_ledger_with_two_jobs_or_none_is_not_the_long_job(tmp_path):
    write_ledger(tmp_path, "two", "long", [LONG_ID, LATER_ID])
    with pytest.raises(ps.PauseError, match="holds 2 accepted jobs"):
        jb.find_long_job("two", tmp_path)
    with pytest.raises(ps.PauseError, match="does not exist"):
        jb.find_long_job("missing", tmp_path)


def test_a_running_job_holds_a_slot_while_its_class_has_a_live_job(tmp_path):
    reads = {LONG_ID: status("running")}
    held = adapter(tmp_path, reads, Prometheus(dsy_admission_live_jobs=3)).view(LONG_ID)
    assert held == ps.JobView(ps.RUNNING, 1)
    none = adapter(tmp_path, reads, Prometheus(dsy_admission_live_jobs=0)).view(LONG_ID)
    assert none == ps.JobView(ps.RUNNING, 0)


def test_a_paused_job_holds_its_slot_until_the_paused_gauge_counts_it(tmp_path):
    reads = {LONG_ID: status("paused")}
    before = adapter(tmp_path, reads, Prometheus(dsy_admission_paused_jobs=0)).view(LONG_ID)
    after = adapter(tmp_path, reads, Prometheus(dsy_admission_paused_jobs=1)).view(LONG_ID)
    assert (before, after) == (ps.JobView(ps.PAUSED, 1), ps.JobView(ps.PAUSED, 0))


def test_a_resume_that_is_pending_still_reads_as_paused(tmp_path):
    reads = {LONG_ID: status("resume-pending")}
    view = adapter(tmp_path, reads, Prometheus(dsy_admission_paused_jobs=0)).view(LONG_ID)
    assert view.state == ps.PAUSED


def test_a_gauge_with_no_series_is_an_error_and_not_a_released_slot(tmp_path):
    jobs = adapter(tmp_path, {LONG_ID: status("paused")}, Prometheus())
    with pytest.raises(ps.PauseError, match="no series"):
        jobs.view(LONG_ID)


def test_the_patched_template_goes_to_the_control_api_for_the_paused_job_only(tmp_path):
    controller = FakeController({"requested": 1})
    jobs = adapter(tmp_path, {}, Prometheus(), controller)
    assert jobs.resume_patched(LONG_ID) == jb.RESUMED
    assert controller.sent == [("long", [LONG_ID], TEMPLATE)]


@pytest.mark.parametrize(
    ("counts", "refusals", "answer"),
    [
        (
            {"refused": 1},
            {"CHECKPOINT_FORMAT_UNREADABLE": 1},
            "refused CHECKPOINT_FORMAT_UNREADABLE",
        ),
        ({"noop": 1}, {}, "noop"),
    ],
)
def test_a_resume_the_api_did_not_take_is_named_by_its_answer(tmp_path, counts, refusals, answer):
    jobs = adapter(tmp_path, {}, Prometheus(), FakeController(counts, refusals))
    assert jobs.resume_patched(LONG_ID) == answer


def test_no_job_is_ahead_when_the_class_admitted_none_in_the_span(tmp_path):
    prometheus = Prometheus(dsy_admission_admitted_total={EPOCH + 100: 3, EPOCH + 400: 3})
    jobs = adapter(tmp_path, {}, prometheus)
    assert jobs.admitted_ahead("long", 100, 400) == []
    ends = [EPOCH + 400, EPOCH + 100]
    assert all(f"@ {t:.0f}" in q for q, t in zip(prometheus.queries, ends, strict=True))


def test_admissions_are_the_counter_at_the_end_less_the_counter_at_the_start(tmp_path):
    """A resume lasts seconds, so the span holds fewer samples than increase() needs; the live
    D.2 run read no series from it."""
    counter = {EPOCH + 100: 4, EPOCH + 400: 5}
    jobs = adapter(
        tmp_path,
        {LONG_ID: status("paused", created=0)},
        Prometheus(dsy_admission_admitted_total=counter),
    )
    assert jobs.admitted_ahead("long", 100, 400) == [
        "1 job(s) of class long, not named by a ledger"
    ]


def test_a_later_submitted_job_admitted_in_the_span_is_named_and_an_older_or_queued_one_is_not(
    tmp_path,
):
    reads = {
        LONG_ID: status("paused", created=0),
        LATER_ID: status("running", created=50, updated=250),
        OTHER_ID: status("accepted", created=60, updated=60),
    }
    jobs = adapter(tmp_path, reads, Prometheus(dsy_admission_admitted_total={EPOCH + 400: 1}))
    assert jobs.admitted_ahead("long", 100, 400) == [LATER_ID]
    older = {**reads, LATER_ID: status("running", created=-50, updated=250)}
    jobs = adapter(tmp_path, older, Prometheus(dsy_admission_admitted_total={EPOCH + 400: 1}))
    assert jobs.admitted_ahead("long", 100, 400) == [
        "1 job(s) of class long, not named by a ledger"
    ]


def test_an_admission_the_ledgers_cannot_name_still_counts_against_the_pause(tmp_path):
    reads = {LONG_ID: status("paused", created=0)}
    jobs = adapter(tmp_path, reads, Prometheus(dsy_admission_admitted_total={EPOCH + 400: 2}))
    assert jobs.admitted_ahead("long", 100, 400) == [
        "2 job(s) of class long, not named by a ledger"
    ]


@pytest.fixture
def paused_long_job(tmp_path):
    """The fake API holding the 60 h job of the long tenant, paused after its workflow started, and
    the ledger that names it."""
    with FakeApi(tenants=("long",)) as api:
        template = json.loads(patch.TEMPLATE.read_text())
        header = {"batch_key": "soak-long-60h-0", "template": template}
        entry = {"index": 0, "seed": 1, "parameters": {}}
        lines = [json.dumps(line).encode() + b"\n" for line in (header, entry)]
        answers = stream(f"{api.dispatch_url}/v1/tenants/long/batches", lines)
        job_id = answers[0]["job_id"]
        api.give_workflow("long", job_id)
        api.set_status("long", job_id, "paused")
        write_ledger(tmp_path, "soak-long-60h", "long", [job_id])
        yield api, job_id


def live_adapter(tmp_path, api, template, bundle):
    return jb.ControlJobs(
        lambda: jb.find_long_job("soak-long-60h", tmp_path),
        template,
        Controller(api.control_url),
        Reads(api.dispatch_url, api.control_url),
        Prometheus(),
        EPOCH,
        ["soak-long-60h"],
        tmp_path,
        bundle=bundle,
    )


def test_the_resume_puts_the_patched_bundle_in_the_tenants_store_and_sends_the_template(
    tmp_path, paused_long_job
):
    api, job_id = paused_long_job
    template, data = json.loads(patch.TEMPLATE.read_text()), patch.bundle_bytes()
    jobs = live_adapter(tmp_path, api, template, data)

    assert jobs.resume_patched(job_id) == jb.RESUMED
    assert api.store.get(template["tasks"]["c0-build"]["params"]["source"]["uri"]) == data
    assert api.patches_of("long", job_id) == [template]


def test_an_upload_the_api_refuses_stops_the_resume_before_the_template_is_sent(
    tmp_path, paused_long_job
):
    api, job_id = paused_long_job
    api.fail("upload", "STORE_UNAVAILABLE")
    template = json.loads(patch.TEMPLATE.read_text())
    jobs = live_adapter(tmp_path, api, template, patch.bundle_bytes())

    with pytest.raises(ps.PauseError, match="upload of the patched bundle answered 503"):
        jobs.resume_patched(job_id)
    assert api.patches_of("long", job_id) == []
