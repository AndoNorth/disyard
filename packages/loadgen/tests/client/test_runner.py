"""The open-loop runner and hold-depth against the fake dispatch API."""

import hashlib
import json
import threading
import time
from datetime import UTC, datetime

import pytest
from dsy_dispatchapi.limits import Limits
from dsy_loadgen.arrival import Backlog, HoldDepthController, PlannedCall, plan, read_depth
from dsy_loadgen.http import HttpError, request, stream
from dsy_loadgen.ledger import LedgerWriter, Reading
from dsy_loadgen.models import RequestLine
from dsy_loadgen.runner import Stop, run_hold_depth, run_open_loop
from dsy_loadgen.summary import summarize, table
from dsy_loadgen.testing import FakeApi

from .conftest import scenario

TEMPLATE = {"schema": "urn:dsy:schema:job:1.0", "tasks": {}}
SHA = hashlib.sha256(b"t").hexdigest()
RUN = "run-1"


def now() -> datetime:
    return datetime.now(UTC)


def body(call: PlannedCall, batch_key: str):
    yield json.dumps({"batch_key": batch_key, "template": TEMPLATE}).encode() + b"\n"
    for index in range(call.entries):
        line = {"index": index, "seed": call.job_base + index, "parameters": {}}
        yield json.dumps(line).encode() + b"\n"


class Sender:
    """Writes the request line before the call, then sends it to the fake and reads its answer."""

    def __init__(self, api: FakeApi, ledger: LedgerWriter, *, pace=None):
        self.api, self.ledger, self.pace = api, ledger, pace
        self.open = self.most_open = 0
        self.answers: dict[int, list[dict]] = {}
        self.lock = threading.Lock()

    def __call__(self, call: PlannedCall, planned_at: int, sent_at: int) -> None:
        batch_key = f"t-{RUN}-{call.call_index}"
        self.ledger.append(
            RequestLine(
                kind="request",
                ts=now(),
                run_id=RUN,
                call_id=str(call.call_index),
                group=call.group,
                call_index=call.call_index,
                batch_key=batch_key,
                tenant=call.tenant,
                entries=call.entries,
                first_index=0,
                last_index=call.entries - 1,
                job_base=call.job_base,
                template_sha256=SHA,
                priority_class="standard",
                job_class="short",
                planned_at=planned_at,
                sent_at=sent_at,
            )
        )
        with self.lock:
            self.open += 1
            self.most_open = max(self.most_open, self.open)
        try:
            url = f"{self.api.dispatch_url}/v1/tenants/{call.tenant}/batches"
            answers = stream(url, body(call, batch_key))
        finally:
            with self.lock:
                self.open -= 1
        self.answers[call.call_index] = answers


@pytest.fixture
def ledger(tmp_path):
    with LedgerWriter.open(tmp_path / "ledger.jsonl") as writer:
        yield writer


def get(api: FakeApi):
    return lambda path: request(api.dispatch_url + path)


# A steady run at the limit of 2 calls in flight.


def test_a_third_call_waits_for_a_slot_and_its_lag_is_in_the_ledger(tmp_path, ledger):
    arrival = {"kind": "steady", "rate_per_s": 50, "entries_per_call": 2, "process": "fixed"}
    calls = plan(scenario(jobs=12, arrival=arrival))
    with FakeApi(latency_s=0.1) as api:
        send = Sender(api, ledger)
        run_open_loop(calls, send, calls_in_flight=2)
        assert api.calls["submit"] == 6
    ledger.flush()
    assert send.most_open == 2
    assert all(len(a) == 3 and a[-1].get("summary") for a in send.answers.values())
    assert sorted(send.answers) == list(range(6))
    summary = summarize(RUN, Reading(tmp_path / "ledger.jsonl"))
    assert summary.calls == 6
    lags = {
        line.call_index: (line.sent_at - line.planned_at) / 1e6
        for line in Reading(tmp_path / "ledger.jsonl")
        if line.kind == "request"
    }
    assert lags[0] < 0.03
    assert lags[2] > 0.04
    assert summary.lag_s.max == pytest.approx(max(lags.values()))
    assert "send lag (s)" in table(summary)


def test_calls_in_flight_is_a_limit_per_tenant(ledger):
    tenants = [{"name": "acme", "shape": "echo"}, {"name": "e2e", "shape": "echo"}]
    arrival = {"kind": "steady", "rate_per_s": 100, "entries_per_call": 1, "process": "fixed"}
    calls = plan(scenario(jobs=8, tenants=tenants, arrival=arrival))
    with FakeApi(latency_s=0.05) as api:
        send = Sender(api, ledger)
        run_open_loop(calls, send, calls_in_flight=1)
    assert send.most_open == 2
    assert len(send.answers) == 8


def test_a_failing_send_stops_the_run_and_raises_its_error():
    calls = plan(
        scenario(jobs=6, arrival={"kind": "steady", "rate_per_s": 100, "entries_per_call": 1})
    )
    sent = []

    def send(call, planned_at, sent_at):
        sent.append(call.call_index)
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        run_open_loop(calls, send, calls_in_flight=1)
    assert len(sent) < 6


class Stopping(Sender):
    """Sets the stop as its first call starts, the way SIGTERM lands while a call is open."""

    def __init__(self, api: FakeApi, ledger, stop: Stop):
        super().__init__(api, ledger)
        self.stop = stop

    def __call__(self, call: PlannedCall, planned_at: int, sent_at: int) -> None:
        self.stop.set()
        super().__call__(call, planned_at, sent_at)


def ends_within(seconds: float, target, *args, **kwargs) -> bool:
    runner = threading.Thread(target=target, args=args, kwargs=kwargs, daemon=True)
    runner.start()
    runner.join(seconds)
    return not runner.is_alive()


def test_a_stop_ends_the_wait_for_the_next_call_once_the_open_call_is_answered(ledger):
    """The soak stops soak-flood in the 3 hours between two of its calls."""
    calls = [
        PlannedCall(0, "acme", "acme", 0, 3, 0, 0),
        PlannedCall(1, "acme", "acme", 3_600_000_000, 3, 3, 0),
    ]
    stop = Stop()
    with FakeApi(latency_s=0.2) as api:
        send = Stopping(api, ledger, stop)
        assert ends_within(5, run_open_loop, calls, send, calls_in_flight=1, stop=stop)
        assert api.calls["submit"] == 1
    assert list(send.answers) == [0] and send.answers[0][-1].get("summary")


def test_a_burst_goes_out_at_once():
    calls = plan(scenario(jobs=300_000))
    starts = []

    def send(call, planned_at, sent_at):
        starts.append((planned_at, sent_at))

    run_open_loop(calls, send, calls_in_flight=2)
    assert len(starts) == 3
    assert all(planned == 0 for planned, _ in starts)


# read_depth.


def test_read_depth_sums_the_scenarios_classes_and_reads_an_empty_object_as_0():
    with FakeApi() as api:
        api.set_depth("acme", [{}])
        assert read_depth(get(api), "acme", ["standard"]) == 0
        cells = {
            "urgent": {"short": 3, "long": 4},
            "standard": {"short": 5},
            "bulk": {"short": 100},
        }
        api.set_depth("acme", [cells])
        assert read_depth(get(api), "acme", ["standard", "urgent"]) == 12
        assert read_depth(get(api), "acme", ["standard"]) == 5
        assert read_depth(get(api), "acme", []) == 0


def test_read_depth_counts_the_accepted_rows_of_the_tenant():
    with FakeApi() as api:
        call = PlannedCall(0, "acme", "acme", 0, 7, 0, 0)
        Sender(api, _Null())(call, 0, 0)
        assert read_depth(get(api), "acme", ["standard"]) == 7
        assert read_depth(get(api), "e2e", ["standard"]) == 0


def test_read_depth_raises_on_a_refusal():
    with FakeApi() as api, pytest.raises(HttpError, match="400|404|403"):
        read_depth(get(api), "nobody", ["standard"])


class _Null:
    def append(self, line) -> None:
        pass


# Hold-depth.

K, HEADROOM = 50, 10
HOLD = {"kind": "hold-depth", "k": K, "headroom": HEADROOM, "poll_s": 0.01}


def held(api: FakeApi, jobs=1000, **arrival) -> HoldDepthController:
    doc = scenario(jobs=jobs, arrival={**HOLD, **arrival})
    return HoldDepthController(doc, lambda tenant, classes: read_depth(get(api), tenant, classes))


def test_hold_depth_launches_no_second_call_while_the_first_is_still_answering():
    with FakeApi(limits=Limits(chunk_entries=10), chunk_delay_s=0.05) as api:
        controller = held(api, calls_in_flight=2)
        first = controller.poll()
        assert [c.entries for c in first] == [K + HEADROOM]
        polls = []
        send = Sender(api, _Null())
        sender = threading.Thread(target=send, args=(first[0], 0, 0))
        sender.start()
        while sender.is_alive():
            polls.append(controller.poll())
            time.sleep(0.01)
        sender.join()
        # The call committed 10 entries at a time, so the depth rose from 0 to K plus headroom.
        assert read_depth(get(api), "acme", ["standard"]) == K + HEADROOM
        assert len(polls) >= 3
        assert polls == [[]] * len(polls)
        controller.finished(first[0])
        assert controller.poll() == []


def test_hold_depth_counts_the_entries_of_its_own_open_calls():
    with FakeApi() as api:
        api.set_depth("acme", [{"standard": {"short": 5}}])
        controller = held(api, k=100, calls_in_flight=2)
        first = controller.poll()[0]
        assert first.entries == 100 + HEADROOM - 5
        # The depth read is still 5, and the open call's entries stand for the rest.
        assert controller.poll() == []
        # 60 of its entries answered leave 45 pending, so the call counts 5 + 45 and the next
        # call tops the tenant up to K plus headroom.
        controller.answered(first, 60)
        assert [c.entries for c in controller.poll()] == [100 + HEADROOM - (5 + 45)]


def test_hold_depth_refuses_a_backlog_unless_it_is_allowed():
    with FakeApi() as api:
        api.set_depth("acme", [{"standard": {"short": 3}}])
        controller = held(api)
        with pytest.raises(Backlog, match="acme already has 3"):
            controller.start()
        assert controller.start(allow_backlog=True) == {"acme": 3}


def test_a_hold_depth_run_records_the_starting_depth_and_sends_every_job(tmp_path, ledger):
    with FakeApi() as api:
        api.set_depth("acme", [{"standard": {"short": 4}}])
        controller = held(api, jobs=130)

        class Drained(Sender):
            def __call__(self, call, planned_at, sent_at):
                super().__call__(call, planned_at, sent_at)
                api.set_depth("acme", [{}])

        send = Drained(api, ledger)
        run_hold_depth(controller, send, ledger=ledger, run_id=RUN, allow_backlog=True)
    ledger.flush()
    depth = [x for x in Reading(tmp_path / "ledger.jsonl") if x.kind == "observation"]
    assert [(o.name, o.tenant, o.value) for o in depth] == [("depth", "acme", 4)]
    sizes = sorted(
        len([x for x in a if x.get("outcome") == "accepted"]) for a in send.answers.values()
    )
    assert sum(sizes) == 130
    assert max(sizes) <= K + HEADROOM


def test_a_stop_ends_hold_depth_once_its_open_call_is_answered(ledger):
    """The soak stops soak-maxload-short, which holds the depth until the soak ends."""
    stop = Stop()
    with FakeApi(latency_s=0.2) as api:
        send = Stopping(api, ledger, stop)
        assert ends_within(5, run_hold_depth, held(api), send, ledger=ledger, run_id=RUN, stop=stop)
        assert api.calls["submit"] == 1
    [answers] = send.answers.values()
    assert sum(a.get("outcome") == "accepted" for a in answers) == K + HEADROOM
    assert answers[-1].get("summary")


def test_a_hold_depth_run_refuses_a_backlog_before_sending(ledger):
    with FakeApi() as api:
        api.set_depth("acme", [{"standard": {"short": 9}}])
        sent = []
        with pytest.raises(Backlog):
            run_hold_depth(held(api), lambda *a: sent.append(a), ledger=ledger, run_id=RUN)
        assert sent == []
        assert api.calls["submit"] == 0


class Model:
    """A queue that drains by a repeating series and takes each call one poll after it launched."""

    def __init__(self, api: FakeApi, depth: int, drains: list[int]):
        self.api, self.depth, self.drains = api, depth, drains
        self.landing: list[PlannedCall] = []
        self.polled: list[int] = []
        self.sizes: list[int] = []

    def read(self, tenant, classes) -> int:
        value = read_depth(get(self.api), tenant, classes)
        self.polled.append(value)
        return value

    def tick(self, controller: HoldDepthController, n: int) -> None:
        for call in self.landing:
            self.depth += call.entries
            controller.finished(call)
        self.depth = max(0, self.depth - self.drains[n % len(self.drains)])
        self.api.set_depth("acme", [{"standard": {"short": self.depth}}])
        self.landing = controller.poll()
        self.sizes += [c.entries for c in self.landing]


def test_hold_depth_keeps_the_depth_at_k_over_200_polls_within_the_bounds():
    max_call = 40
    with FakeApi() as api:
        model = Model(api, K + HEADROOM, [10, 25, 5, 35, 15, 0, 30])
        doc = scenario(jobs=100_000, arrival={**HOLD, "max_call": max_call})
        controller = HoldDepthController(doc, model.read)
        for n in range(200):
            model.tick(controller, n)
    assert len(model.polled) == 200
    below = 0
    for depth in model.polled:
        below = below + 1 if depth < K else 0
        assert below <= 2
    assert max(model.polled) <= K + HEADROOM + max_call
    assert max(model.sizes) <= max_call
    assert sum(1 for s in model.sizes if s) > 20


def test_hold_depth_never_sizes_a_call_above_max_call():
    with FakeApi() as api:
        controller = held(api, max_call=20)
        assert [c.entries for c in controller.poll()] == [20]


def test_hold_depth_stops_at_the_jobs_of_the_scenario():
    with FakeApi() as api:
        controller = held(api, jobs=7)
        [call] = controller.poll()
        assert call.entries == 7
        assert not controller.done
        controller.finished(call)
        assert controller.done
        assert controller.poll() == []
