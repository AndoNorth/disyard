"""The close of a failure scenario's batches: each batch with a job open is cancelled, and the close
waits until none is, so no job the scenario submitted outlives it.

Intent: after any scenario of the catalogue, pass or fail, no job it submitted is still open, so
`just failures` runs the whole catalogue without a cancel by hand. A run on the ci preset left about
1,600 jobs of earlier scenarios open, and the scenarios after them ran out of time.
"""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from dsy_faults import batches
from dsy_faults.batches import Batch

ROOT = Path(__file__).resolve().parents[3]
VECTORS = ROOT / "contracts/api/vectors"
# A batch of the cancel_single scenario as the dispatch API of the ci preset answered it, with its
# one job running.
RUNNING = b'{"batch_id":"ff39c881-2964-5b5c-99d9-8f07885fefcf","total":1,"counts":{"running":1}}'
NOT_FOUND = (
    b'{"code":"BATCH_NOT_FOUND","message":"tenant e2e has no batch e2e-000000000000",'
    b'"trace_id":"c699a6481855cddca56ffe0bd953c2a1"}'
)
OURS = Batch("e2e", "e2e-b3c2fe587dce")
ENDED = Batch("e2e", "e2e-5d0c1a9e7b42")
NEVER = Batch("e2e", "e2e-000000000000")


class Platform:
    """Open jobs per batch, as a cluster holds them. A cancel requests the end of every job of its
    batch that exists when it runs, and the job ends on the read after it."""

    def __init__(self, opened: dict[Batch, int]):
        self.opened = dict(opened)
        self.requested: dict[Batch, int] = {}
        self.cancels: list[Batch] = []
        self.late: dict[Batch, int] = {}
        self.stuck = False

    def open_jobs(self, batch: Batch) -> int:
        if not self.stuck:
            self.opened[batch] = self.opened.get(batch, 0) - self.requested.pop(batch, 0)
        return self.opened.get(batch, 0)

    def cancel(self, batch: Batch) -> None:
        self.cancels.append(batch)
        self.requested[batch] = self.opened.get(batch, 0)
        # A submit still in flight adds jobs after the first cancel.
        self.opened[batch] = self.opened.get(batch, 0) + self.late.pop(batch, 0)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def close(platform: Platform, listed: list[Batch], clock: Clock, **kwargs) -> batches.Closed:
    return batches.close(
        listed, platform.open_jobs, platform.cancel, clock=clock, pause=clock.sleep, **kwargs
    )


def test_each_batch_with_a_job_open_is_cancelled_and_waited_for_until_none_is():
    platform = Platform({OURS: 1, ENDED: 0})
    clock = Clock()

    closed = close(platform, [OURS, ENDED, NEVER], clock)

    assert platform.cancels == [OURS]
    assert closed.cancelled == {OURS: 1}
    assert closed.left == {}
    assert platform.opened[OURS] == 0
    assert batches.summary("cancel_single", closed) == [
        "closed cancel_single: cancelled 1 job open in 1 of 3 batches, none open after 5 s"
    ]


def test_a_scenario_whose_jobs_all_ended_sends_no_cancel():
    platform = Platform({ENDED: 0})

    closed = close(platform, [ENDED, NEVER], Clock())

    assert platform.cancels == []
    assert batches.summary("poison_task", closed) == [
        "closed poison_task: 2 batches noted, no job open"
    ]


def test_a_job_a_submit_added_after_the_first_cancel_is_reached_by_a_later_one():
    platform = Platform({OURS: 1000})
    platform.late[OURS] = 50
    clock = Clock()

    closed = close(platform, [OURS], clock, resend_s=60.0, every_s=5.0)

    assert platform.cancels == [OURS, OURS]
    assert closed.left == {}
    assert closed.took_s == 65.0


def test_a_batch_still_open_when_the_patience_runs_out_is_reported_with_its_open_jobs():
    platform = Platform({OURS: 3})
    platform.stuck = True

    closed = close(platform, [OURS], Clock(), patience_s=30.0, resend_s=10.0, every_s=5.0)

    assert platform.cancels == [OURS, OURS, OURS, OURS]
    assert closed.left == {OURS: 3}
    assert batches.summary("control_in_outage", closed) == [
        "closed control_in_outage: cancelled 3 jobs open in 1 of 1 batch, "
        "1 batch still open after 30 s",
        "left open control_in_outage: batch e2e-b3c2fe587dce of tenant e2e: 3 jobs",
    ]


def test_a_read_or_a_cancel_that_fails_is_tried_again_and_named_when_it_never_works():
    platform = Platform({OURS: 1})
    reads = iter([ConnectionRefusedError(111, "Connection refused")])
    refusals = iter([ConnectionResetError(104, "Connection reset by peer")])

    def open_jobs(batch: Batch) -> int:
        if (error := next(reads, None)) is not None:
            raise error
        return platform.open_jobs(batch)

    def cancel(batch: Batch) -> None:
        if (error := next(refusals, None)) is not None:
            raise error
        platform.cancel(batch)

    clock = Clock()
    closed = batches.close(
        [OURS], open_jobs, cancel, resend_s=10.0, every_s=5.0, clock=clock, pause=clock.sleep
    )

    assert closed.cancelled == {OURS: "unread: [Errno 111] Connection refused"}
    assert closed.left == {}

    def refused(_batch: Batch) -> None:
        raise ConnectionRefusedError(111, "Connection refused")

    clock = Clock()
    closed = batches.close(
        [OURS], lambda _b: 1, refused, patience_s=10.0, clock=clock, pause=clock.sleep
    )
    assert closed.left == {OURS: "1 job, cancel failed: [Errno 111] Connection refused"}


@pytest.fixture
def api(tmp_path) -> Iterator[tuple[batches.Api, list[tuple[str, str, bytes]]]]:
    """The close's calls against an in-test listener on 127.0.0.1 that answers as the dispatch and
    control listeners do, named by a host port map of its own."""
    calls: list[tuple[str, str, bytes]] = []
    answers = {
        ("GET", f"/v1/tenants/e2e/batches/{OURS.key}"): (200, RUNNING),
        ("GET", f"/v1/tenants/e2e/batches/{ENDED.key}"): (
            200,
            (VECTORS / "batch-summary/valid/all-ended.json").read_bytes(),
        ),
        ("GET", "/v1/tenants/e2e/batches/e2e-9c41d07a2b55"): (
            200,
            (VECTORS / "batch-summary/valid/counts.json").read_bytes(),
        ),
        ("POST", f"/v1/tenants/e2e/batches/{OURS.key}/cancel"): (
            200,
            (VECTORS / "control-answer/valid/applied.json").read_bytes().strip()
            + b"\n"
            + (VECTORS / "summary-line/valid/control.json").read_bytes().strip()
            + b"\n",
        ),
    }

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def handle_call(self) -> None:
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            calls.append((self.command, self.path, body))
            status, answer = answers.get((self.command, self.path), (404, NOT_FOUND))
            self.send_response(status)
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        do_GET = do_POST = handle_call

        def log_message(self, *args) -> None:
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    ports = tmp_path / "ports.yaml"
    ports.write_text(
        "ports:\n"
        f"  - {{name: control-api, host_port: {port}, node_port: 30080}}\n"
        f"  - {{name: dispatch-api, host_port: {port}, node_port: 30081}}\n"
    )
    yield batches.Api(ports=ports), calls
    httpd.shutdown()
    httpd.server_close()


def test_the_open_jobs_of_a_batch_are_those_at_a_status_the_contract_does_not_call_terminal(api):
    client, _ = api

    assert client.open_jobs(OURS) == 1
    assert client.open_jobs(ENDED) == 0
    # 9,000 accepted and 32 running beside 968 succeeded.
    assert client.open_jobs(Batch("e2e", "e2e-9c41d07a2b55")) == 9032
    assert client.open_jobs(NEVER) == 0


def test_a_cancel_asks_the_control_listener_to_cancel_the_whole_batch_with_its_reason(api):
    client, calls = api

    client.cancel(OURS)
    client.cancel(NEVER)

    reason = b'{"reason": "failure scenario ended"}'
    assert calls == [
        ("POST", f"/v1/tenants/e2e/batches/{OURS.key}/cancel", reason),
        ("POST", f"/v1/tenants/e2e/batches/{NEVER.key}/cancel", reason),
    ]


def test_a_batch_is_noted_once_from_every_process_of_a_run_and_never_outside_one(tmp_path):
    path = tmp_path / "poison_message.batches"
    environ = {batches.NOTES_ENV: str(path)}

    batches.note("e2e", OURS.key, environ)
    batches.note("e2e", ENDED.key, environ)
    batches.note("e2e", OURS.key, environ)
    batches.note("e2e", NEVER.key, {})

    assert batches.noted(path) == [OURS, ENDED]
    assert [json.loads(line) for line in path.read_text().splitlines()] == [
        {"tenant": "e2e", "batch_key": OURS.key},
        {"tenant": "e2e", "batch_key": ENDED.key},
        {"tenant": "e2e", "batch_key": OURS.key},
    ]
    assert batches.noted(tmp_path / "flood.batches") == []
