"""Intent: the pause adapter (Jobs over the control API, the class gauges and the load ledgers)
answers the three questions `run_pause` asks, against fakes of those surfaces: what state the long
job is in and whether it holds a slot, what the patched resume answered, and which jobs of its class
went ahead of it."""

from collections import Counter

import pytest
from dsy_characterize.soak import jobs as jb
from dsy_characterize.soak import pause as ps
from dsy_loadgen.control import Outcome
from dsy_loadgen.ledger import LedgerWriter, RunDir
from dsy_loadgen.models import CallLine, EntryLine, RequestLine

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
    prometheus = Prometheus(dsy_admission_admitted_total=0)
    jobs = adapter(tmp_path, {}, prometheus)
    assert jobs.admitted_ahead("long", 100, 400) == []
    assert "[300s]" in prometheus.queries[0]
    assert f"@ {EPOCH + 400:.0f}" in prometheus.queries[0]


def test_a_later_submitted_job_admitted_in_the_span_is_named_and_an_older_or_queued_one_is_not(
    tmp_path,
):
    reads = {
        LONG_ID: status("paused", created=0),
        LATER_ID: status("running", created=50, updated=250),
        OTHER_ID: status("accepted", created=60, updated=60),
    }
    jobs = adapter(tmp_path, reads, Prometheus(dsy_admission_admitted_total=1))
    assert jobs.admitted_ahead("long", 100, 400) == [LATER_ID]
    older = {**reads, LATER_ID: status("running", created=-50, updated=250)}
    jobs = adapter(tmp_path, older, Prometheus(dsy_admission_admitted_total=1))
    assert jobs.admitted_ahead("long", 100, 400) == [
        "1 job(s) of class long, not named by a ledger"
    ]


def test_an_admission_the_ledgers_cannot_name_still_counts_against_the_pause(tmp_path):
    reads = {LONG_ID: status("paused", created=0)}
    jobs = adapter(tmp_path, reads, Prometheus(dsy_admission_admitted_total=2))
    assert jobs.admitted_ahead("long", 100, 400) == [
        "2 job(s) of class long, not named by a ledger"
    ]
