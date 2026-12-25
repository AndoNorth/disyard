"""The verdicts of E.2 against fakes (issue #1021): control requests accepted while Temporal is down
are applied once it is back with the accepted-job count unchanged and no slot freed before the task
stopped, and a 100,000-job call killed part way and sent again leaves exactly one row per entry. The
resend of that call runs against a listener on 127.0.0.1."""

import json
import socket
import threading
from collections import Counter
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from dsy_acceptance.clients import api
from dsy_acceptance.e2e import TENANT
from dsy_acceptance.failures.engines import control, control_live
from dsy_acceptance.failures.intake import wiring
from dsy_acceptance.failures.intake.harness import Run, entry_for
from dsy_faults.bounds import REPO_ROOT
from dsy_faults.record import read
from dsy_keys import job_id as job_id_of
from dsy_workflow.harness import echo_params

OUTAGE_ID = "control_in_outage"
KILLED_ID = "api_killed_100k"


class Marks:
    def disruption(self, *args):
        self.args = args


@pytest.fixture
def make_run(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_PRESET", "ci")
    monkeypatch.setenv("DSY_HOST", "host")
    monkeypatch.setenv("DSY_SHA", "a" * 40)

    def make(scenario_id: str) -> Run:
        return Run(entry_for(scenario_id), tmp_path, Marks())

    return make


def row(type_, at=0.0):
    return SimpleNamespace(
        type=f"dev.dsy.{type_}.v1", event_time=datetime.fromtimestamp(at, UTC), task_id=None
    )


class Outage:
    """Three jobs, of which the first has a task running. The requests are recorded while Temporal
    is down and delivered once it is back, and a delivery ends each job in the status of its
    action."""

    def __init__(self, **faults):
        self.faults = faults
        self.down = False
        self.sent: dict[str, str] = {}
        self.delivered: set[str] = set()
        self.ids: list[str] = []
        self.count = 3
        self.stop_at = 100.0

    def submit(self, count):
        self.ids = [f"job-{n}" for n in range(count)]
        return self.ids

    def running(self, ids):
        return [] if self.faults.get("idle") else ids[:1]

    def take_down(self):
        self.down = True

    def unreachable(self):
        return self.down

    def bring_back(self):
        self.down = False
        self.delivered |= set(self.sent)
        if self.faults.get("lost"):
            self.count -= 1

    def ready(self):
        return not self.down

    def request(self, action, ids):
        for job in ids:
            self.sent[job] = action
            if self.faults.get("early"):
                self.delivered.add(job)
        return [{"outcome": "requested"} for _ in ids]

    def undelivered(self, ids):
        return len([j for j in self.sent if j not in self.delivered])

    def accepted(self):
        return self.count

    def status(self, job):
        if job in self.delivered:
            return {"cancel": "cancelled", "pause": "paused"}[self.sent[job]]
        return "running"

    def events(self, job):
        ended = self.stop_at - 1.0 if self.faults.get("early_end") else self.stop_at + 1.0
        return [row("job.accepted"), row("job.cancelled", ended)]

    def workflows(self, ids):
        return Counter({j: 2 if self.faults.get("doubled") else 1 for j in ids})

    def stopped(self, ids):
        return {j: self.stop_at for j in ids}

    def live(self):
        # A job that is not quiescent still holds its slot, so the count drops only after the stop.
        if self.faults.get("slot_early") and self.down and self.sent:
            return 0.0
        return 3.0

    def cap(self):
        return 2.0 if self.faults.get("over_cap") else 5.0


def go(make_run, **faults):
    run = make_run(OUTAGE_ID)
    world = Outage(**faults)
    verdict = control.control_in_outage(
        run,
        submit=world.submit,
        running=world.running,
        take_down=world.take_down,
        unreachable=world.unreachable,
        bring_back=world.bring_back,
        ready=world.ready,
        request=world.request,
        undelivered=world.undelivered,
        accepted=world.accepted,
        status=world.status,
        events=world.events,
        workflows=world.workflows,
        stopped=world.stopped,
        live=world.live,
        cap=world.cap,
        jobs=3,
        wait_s=1.0,
        outage_s=0.0,
        bound_s=1.0,
        ended_s=1.0,
        restore_s=1.0,
    )
    return world, run, verdict


def test_requests_taken_while_temporal_is_down_are_applied_after_it_returns(make_run):
    world, run, verdict = go(make_run)
    assert verdict.outcome == "pass" and all(verdict.invariants.values())
    assert world.sent == {"job-0": "cancel", "job-1": "pause", "job-2": "pause"}
    assert "2 requests were recorded and not delivered" not in run.observed
    assert "3 requests were recorded and not delivered, 3 live jobs" in run.observed
    assert run.observed[-1] == "live-job cap 5, largest live jobs sampled 3"
    assert "the scenario held Temporal down for 0 s" in run.observed
    assert verdict.recovered_s is not None


def test_the_record_times_each_step_of_the_recovery_from_the_outage_start(make_run):
    """Issue #1211: the slow step of control_in_outage cannot be named without per-step times."""
    _, run, _ = go(make_run)
    steps = [line for line in run.observed if "after Temporal went down" in line]
    assert [line.split(" ")[0] for line in steps] == ["Temporal", "requests", "job", "tasks"]
    assert any(line.startswith("requests delivered: ") and "of 3" in line for line in steps)
    assert any(line.startswith("job status changes: ") and "of 3" in line for line in steps)
    assert any(line.startswith("tasks stopped: ") and "of 1" in line for line in steps)


def test_the_record_it_writes_holds_the_bound_and_the_invariants_of_the_catalogue_entry(make_run):
    _, run, verdict = go(make_run)
    written = read(run.finish(verdict.outcome, verdict.invariants, verdict.recovered_s))
    assert written.bound.value_s == 187.0
    assert set(written.invariants) == {"no_job_lost", "no_job_doubled", "caps_hold"}


@pytest.mark.parametrize(
    ("fault", "broken"),
    [
        ("lost", {"no_job_lost", "no_job_doubled"}),
        ("doubled", {"no_job_doubled"}),
        ("over_cap", {"caps_hold"}),
        ("early", set()),
        ("slot_early", set()),
        ("early_end", set()),
    ],
)
def test_each_way_the_promise_breaks_fails_the_run(make_run, fault, broken):
    _, _, verdict = go(make_run, **{fault: True})
    assert verdict.outcome == "fail"
    assert {name for name, held in verdict.invariants.items() if not held} == broken


def test_a_run_with_no_task_running_is_not_reachable(make_run):
    _, run, verdict = go(make_run, idle=True)
    assert verdict.outcome == "not_reachable" and verdict.recovered_s is None
    assert run.observed == ["no a task running within 1 s"]


def answers(*outcomes):
    return [{"index": n, "outcome": o} for n, o in enumerate(outcomes)]


@pytest.mark.parametrize(
    ("first", "resend", "covered", "twice"),
    [
        (["accepted", "accepted"], ["duplicate", "duplicate", "accepted", "accepted"], True, []),
        (["accepted"], ["accepted", "accepted", "accepted", "accepted"], True, [0]),
        ([], ["accepted", "accepted", "accepted"], False, []),
    ],
)
def test_the_resend_covers_each_entry_once_and_no_entry_is_accepted_twice(
    first, resend, covered, twice
):
    counted = control.tally(answers(*first), answers(*resend), 4)
    assert (counted.covered, counted.accepted_twice) == (covered, twice)


def test_an_entry_answered_twice_in_the_resend_does_not_cover_the_call():
    again = [{"index": n % 2, "outcome": "accepted"} for n in range(4)]
    assert control.tally([], again, 4).covered is False


class Call:
    def __init__(self, answers, running=True):
        self.answers, self.running = answers, running

    def join(self, timeout_s=None):
        self.running = False

    def is_running(self):
        return self.running


class Killed:
    """A call of `entries` entries that has `reached` rows when it is killed, with the rows of the
    resend added by the faults."""

    def __init__(self, entries=20, reached=6, **faults):
        self.entries, self.reached, self.faults = entries, reached, faults
        self.total, self.keys, self.killed, self.dead = 0, 0, False, False

    def send(self):
        self.call = Call([{"index": n, "outcome": "accepted"} for n in range(self.reached)])
        self.total = self.keys = self.reached
        return self.call

    def rows(self):
        if self.faults.get("finishes") and not self.killed:
            self.call.running = False
        return self.total, self.keys

    def kill(self):
        self.killed = True

    def ready(self):
        return not self.faults.get("never_ready")

    def resend(self):
        first = self.reached
        if not self.faults.get("lost"):
            self.total = self.keys = self.entries
        if self.faults.get("twice_key"):
            self.keys -= 1
        answers = [
            {"index": n, "outcome": "duplicate" if n < first else "accepted"}
            for n in range(self.entries)
        ]
        if self.faults.get("accepted_again"):
            answers[0]["outcome"] = "accepted"
        # The call ends with a summary line, which answers no entry.
        answers = answers[:-1] if self.faults.get("short") else answers
        return [*answers, {"summary": {}}]

    def published(self):
        return 0 if self.faults.get("unpublished") else self.total


def killed(make_run, **faults):
    run = make_run(KILLED_ID)
    world = Killed(**faults)
    verdict = control.api_killed(
        run,
        send=world.send,
        rows=world.rows,
        published=world.published,
        kill=world.kill,
        ready=world.ready,
        resend=world.resend,
        entries=20,
        part=5,
        wait_s=1.0,
        bound_s=0.2,
        patience_s=0.2,
    )
    return world, run, verdict


def test_a_killed_call_sent_again_leaves_each_entry_as_one_row(make_run):
    world, run, verdict = killed(make_run)
    assert world.killed and verdict.outcome == "pass" and all(verdict.invariants.values())
    assert "20 accepted rows, 20 distinct keys, 20 published" in run.observed
    assert any("answered 14 accepted and 6 duplicate, 0 otherwise" in line for line in run.observed)


@pytest.mark.parametrize(
    ("fault", "broken"),
    [
        ("lost", {"no_job_lost"}),
        ("short", {"no_job_lost"}),
        ("twice_key", {"no_job_doubled"}),
        ("accepted_again", {"no_job_doubled"}),
    ],
)
def test_a_lost_or_doubled_entry_fails_the_run(make_run, fault, broken):
    _, _, verdict = killed(make_run, **{fault: True})
    assert verdict.outcome == "fail"
    assert {name for name, held in verdict.invariants.items() if not held} == broken


def test_a_call_that_ends_before_the_rows_to_kill_at_is_not_reachable(make_run):
    world, run, verdict = killed(make_run, reached=3, finishes=True)
    assert not world.killed and verdict.outcome == "not_reachable"
    assert "the call ended with 3 of the 5 rows before a kill" in run.observed[0]


def test_a_replacement_that_never_answers_fails_before_the_resend(make_run):
    _, _, verdict = killed(make_run, never_ready=True)
    assert verdict.outcome == "fail" and verdict.invariants["no_job_lost"] is False


VECTORS = REPO_ROOT / "contracts/api/vectors"
ACCEPTED = json.loads((VECTORS / "entry-answer/valid/accepted.json").read_bytes())
SUBMITTED = (VECTORS / "summary-line/valid/submit.json").read_bytes().strip() + b"\n"
CREATED = json.loads((VECTORS / "object-answer/valid/created-source.json").read_bytes())


class Dispatch:
    """A listener that serves each submit call by the next of `plays`: `drop` reads the call and
    closes before a status line, `part` answers the first half of its entries and closes, and `all`
    answers every entry and the summary. `bodies` holds the body of each call."""

    def __init__(self, *plays: str):
        self.plays = list(plays)
        self.bodies: list[bytes] = []
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.listener.getsockname()[1]}"
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while self.plays:
            conn, _ = self.listener.accept()
            with conn, conn.makefile("rb") as reader:
                while reader.readline() not in (b"\r\n", b""):
                    pass
                body = b""
                while size := int(reader.readline(), 16):
                    body += reader.read(size)
                    reader.readline()
                reader.readline()
                self.bodies.append(body)
                play = self.plays.pop(0)
                if play == "drop":
                    continue
                header, *entries = (json.loads(line) for line in body.splitlines())
                if play == "part":
                    entries = entries[: len(entries) // 2]
                key = header["batch_key"]
                lines = [
                    json.dumps(
                        {
                            **ACCEPTED,
                            "index": e["index"],
                            "job_id": job_id_of(TENANT, f"{key}/{e['index']}"),
                        }
                    ).encode()
                    + b"\n"
                    for e in entries
                ]
                conn.sendall(
                    b"HTTP/1.1 200 OK\r\nContent-Type: application/x-ndjson\r\n"
                    b"Connection: close\r\n\r\n"
                    + b"".join(lines)
                    + (SUBMITTED if play == "all" else b"")
                )


@pytest.fixture
def dispatch():
    started: list[Dispatch] = []

    def start(*plays: str) -> Dispatch:
        started.append(Dispatch(*plays))
        return started[-1]

    yield start
    for listener in started:
        listener.listener.close()


def test_the_resend_sends_the_whole_call_again_until_one_call_answers_every_entry(
    dispatch, monkeypatch
):
    """Intent: once the dispatch pod is killed, the resend carries on until every entry of the call
    is answered. On the cluster the first resend ended before its status line with no error, and
    the resend stopped there with 89,000 of the 100,000 entries never sent again."""
    entries = 20
    server = dispatch("drop", "part", "all")
    monkeypatch.setattr(control_live, "DISPATCH", server.url)
    document = api.template(CREATED["reference"], echo_params())
    key = api.batch_key()
    seen = wiring.Crashes(
        wiring.Intake(api.Api(server.url, server.url, TENANT), document, "", ""), None, ""
    )
    seen.key, seen.lines = key, api.batch(key, document, entries)
    seen.ids = [job_id_of(TENANT, f"{key}/{n}") for n in range(entries)]

    answers = control_live.Killed(seen).resend(60.0)

    assert server.bodies == [b"".join(seen.lines)] * 3
    assert [a["index"] for a in answers if "index" in a] == list(range(entries))
