"""Annotations carry the scenario id and verdict for a run and a region for each disruption."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
from dsy_faults.annotate import TAG, AnnotationError, Annotator


class Grafana(BaseHTTPRequestHandler):
    """Keeps what it is sent, and answers a read with the annotations it holds."""

    stored: list[dict]
    requests: list[tuple[str, str, str | None, dict | None]]

    def _answer(self, payload):
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _record(self, body):
        self.requests.append((self.command, self.path, self.headers.get("Authorization"), body))

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self._record(body)
        self.stored.append({"id": len(self.stored) + 1, **body})
        self._answer({"id": len(self.stored)})

    def do_GET(self):
        self._record(None)
        self._answer(self.stored)

    def do_DELETE(self):
        self._record(None)
        self.stored[:] = [a for a in self.stored if f"/{a['id']}" != self.path[-2:]]
        self._answer({})

    def log_message(self, *args):
        pass


@pytest.fixture
def grafana():
    handler = type("Bound", (Grafana,), {"stored": [], "requests": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    Thread(target=server.serve_forever, daemon=True).start()
    handler.url = f"http://127.0.0.1:{server.server_address[1]}"
    yield handler
    server.shutdown()
    server.server_close()


def test_a_run_annotation_carries_the_scenario_id_and_verdict_as_tags(grafana):
    Annotator(grafana.url, "pw").run("worker_crash_hard", "pass", at_s=100.0)
    assert [r[3] for r in grafana.requests] == [
        {
            "text": "worker_crash_hard: pass",
            "tags": [TAG, "run", "scenario:worker_crash_hard", "verdict:pass"],
            "time": 100000,
        }
    ]


def test_a_disruption_annotation_spans_the_injection_to_its_end(grafana):
    Annotator(grafana.url, "pw").disruption("worker_crash_hard", "delete_pod", 100.0, 130.5)
    body = grafana.requests[0][3]
    assert (body["time"], body["timeEnd"]) == (100000, 130500)


def test_the_credential_is_sent_as_the_admin_basic_login(grafana):
    Annotator(grafana.url, "pw").post("x", [])
    assert grafana.requests[0][2] == "Basic YWRtaW46cHc="


def test_an_annotation_is_read_back_with_its_tags_and_gone_once_deleted(grafana):
    annotator = Annotator(grafana.url, "pw")
    note = annotator.post("x", ["a"], 1.0)
    assert [(n.id, n.tags) for n in annotator.read(["a"])] == [(note, [TAG, "a"])]
    annotator.delete(note)
    assert annotator.read(["a"]) == []


def test_an_unreachable_grafana_raises_the_typed_error():
    with pytest.raises(AnnotationError):
        Annotator("http://127.0.0.1:1", "pw").post("x", [])


@pytest.mark.failure
def test_an_annotation_is_written_and_read_back_with_its_tags_then_removed():
    """Needs the Grafana of `DSY_OBS=on just up` on 127.0.0.1:13000."""
    annotator = Annotator()
    note = annotator.run("i2_live_check", "pass")
    try:
        read = [a for a in annotator.read(["scenario:i2_live_check"]) if a.id == note]
        assert [(a.text, sorted(a.tags)) for a in read] == [
            (
                "i2_live_check: pass",
                sorted([TAG, "run", "scenario:i2_live_check", "verdict:pass"]),
            )
        ]
    finally:
        annotator.delete(note)
    assert [a for a in annotator.read(["scenario:i2_live_check"]) if a.id == note] == []
