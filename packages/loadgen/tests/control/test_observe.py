"""The observers: the wait for the reconciler, the missing-stack rule and the annotations."""

import base64
import json
import os
import threading
import urllib.request
from contextlib import contextmanager
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest
from dsy_loadgen.ledger import LedgerWriter, RunDir, read
from dsy_loadgen.models import Observers
from dsy_loadgen.observe import Annotator, PrometheusSource, RunObserver, Unavailable
from dsy_loadgen.reconcile import SystemClock

RUN = {"run_id": "r1", "points": ["p1"]}
LAST_ENTRY = 1_000.0
OFF = {"mode": "off"}
AUTO = {"mode": "auto"}


class FakeClock:
    def __init__(self, start=LAST_ENTRY + 1):
        self.time = start

    def now(self):
        return self.time

    def sleep(self, seconds):
        self.time += seconds


class Server:
    def __init__(self, handler):
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.address = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self):
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture
def serve():
    servers = []

    def start(handler):
        servers.append(Server(handler))
        return servers[-1]

    yield start
    for server in servers:
        server.close()


def scripted_prometheus(serve, clock, samples, live=4, open_=7):
    """Answers the gauge with the latest of `samples`, pairs of (scrape time, value), that is not
    after the clock, the way a scrape interval would; the query time is not its sample time."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            expr = parse_qs(urlsplit(self.path).query)["query"][0]
            seen = [s for s in samples if s[0] <= clock.now()]
            if "unpublished" in expr:
                value = (seen[-1][1] if "timestamp" not in expr else seen[-1][0]) if seen else None
            else:
                value = live if "live" in expr else open_
            result = [] if value is None else [{"metric": {}, "value": [clock.now(), str(value)]}]
            body = json.dumps({"status": "success", "data": {"result": result}}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = serve(Handler)

    @contextmanager
    def connect():
        yield server.address

    return PrometheusSource(connect)


def observer(tmp_path, source=None, annotator=None, clock=None, wait=False, timeout=600.0, **modes):
    directory = RunDir("r1", tmp_path).create()
    writer = LedgerWriter.open(directory.ledger)
    warnings = []
    config = Observers.model_validate(
        {
            "prometheus": {"wait_published": wait, "wait_timeout_s": timeout} | modes.get("p", {}),
            "grafana": {"mode": "off"} | modes.get("g", {}),
        }
    )
    watcher = RunObserver(
        config, writer, prometheus=source, annotator=annotator, clock=clock or FakeClock(),
        warn=warnings.append,
    )  # fmt: skip
    return watcher, directory, warnings, writer


def ledger(directory, writer, kind):
    writer.flush()
    lines, _ = read(directory.ledger)
    return [line for line in lines if line.kind == kind]


def test_the_wait_ends_on_the_zero_read_after_the_last_answer(tmp_path, serve):
    clock = FakeClock()
    samples = [(LAST_ENTRY - 30, 0), (LAST_ENTRY + 20, 3), (LAST_ENTRY + 80, 0)]
    watcher, directory, warnings, writer = observer(
        tmp_path, scripted_prometheus(serve, clock, samples), clock=clock, wait=True
    )
    watcher.before_run(RUN)
    watcher.after_run({**RUN, "last_entry_at": LAST_ENTRY})
    notes = [n.text for n in ledger(directory, writer, "note")]
    assert notes == ["unpublished jobs reached 0 80 s after the last answer"]
    assert warnings == []
    values = [o.value for o in ledger(directory, writer, "observation") if o.name == "unpublished"]
    assert values[0] == 3.0 and values[-1] == 0.0 and values.count(0.0) == 1


def test_the_wait_times_out_with_a_warning_and_a_note(tmp_path, serve):
    clock = FakeClock()
    watcher, directory, warnings, writer = observer(
        tmp_path, scripted_prometheus(serve, clock, [(LAST_ENTRY + 5, 2)]),
        clock=clock, wait=True, timeout=60.0,
    )  # fmt: skip
    watcher.before_run(RUN)
    watcher.after_run({**RUN, "last_entry_at": LAST_ENTRY})
    (note,) = ledger(directory, writer, "note")
    assert "wait_timeout_s 60" in note.text
    assert warnings == [f"warning: {note.text}"]
    assert 60 <= clock.now() - (LAST_ENTRY + 1) < 70


class Down(Annotator):
    def annotate(self, text, tags, at):
        raise Unavailable("connection refused")


def unreachable():
    @contextmanager
    def connect():
        raise Unavailable("no forward to prometheus")
        yield

    return PrometheusSource(connect)


def test_missing_stacks_warn_once_each_and_the_run_goes_on(tmp_path):
    watcher, directory, warnings, writer = observer(
        tmp_path, unreachable(), Down(), wait=True, g={"mode": "auto"}
    )
    watcher.before_run(RUN)
    watcher.on_control({"action": "cancel", "run_id": "r1"})
    watcher.after_run({**RUN, "last_entry_at": LAST_ENTRY})
    notes = [n.text for n in ledger(directory, writer, "note")]
    assert len(warnings) == len(notes) == 2
    assert notes[0].startswith("prometheus:") and "wait_published skipped" in notes[0]
    assert notes[1].startswith("grafana:")


def test_off_observers_say_nothing(tmp_path):
    watcher, directory, warnings, writer = observer(
        tmp_path, unreachable(), Down(), p={"mode": "off"}, g={"mode": "off"}
    )
    watcher.before_run(RUN)
    watcher.after_run(RUN)
    assert warnings == [] and ledger(directory, writer, "note") == []


class FakeGrafana:
    def __init__(self, serve):
        self.notes = []
        notes = self.notes

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers["Content-Length"])
                notes.append((json.loads(self.rfile.read(length)), self.headers["Authorization"]))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *args):
                pass

        self.server = serve(Handler)


def test_annotations_mark_start_control_and_end_without_a_job_id(tmp_path, serve, monkeypatch):
    monkeypatch.setenv("DSY_STATE_DIR", str(tmp_path))
    (tmp_path / "grafana.credential").write_text("secret\n")
    grafana = FakeGrafana(serve)
    watcher, directory, warnings, writer = observer(
        tmp_path,
        unreachable(),
        Annotator(grafana.server.address),
        p={"mode": "off"},
        g={"mode": "auto"},
    )
    watcher.before_run(RUN)
    watcher.on_control({"action": "cancel", "run_id": "r1", "job_ids": ["a" * 36]})
    watcher.after_run(RUN)
    sent = [body for body, _ in grafana.notes]
    assert [b["tags"] for b in sent] == [["load", "start"], ["load", "control"], ["load", "end"]]
    assert all("r1" in b["text"] and "p1" in b["text"] for b in sent)
    assert not any("a" * 36 in b["text"] for b in sent)
    assert {auth for _, auth in grafana.notes} == {"Basic YWRtaW46c2VjcmV0"}
    assert warnings == []


def test_a_missing_credential_is_an_unavailable_grafana(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_STATE_DIR", str(tmp_path))
    with pytest.raises(Unavailable, match="credential"):
        Annotator().annotate("x", ["load"], 0)


def _stack_on() -> bool:
    try:
        urllib.request.urlopen("http://127.0.0.1:13000/api/health", timeout=2)
    except OSError:
        return False
    return True


@pytest.mark.cluster
@pytest.mark.skipif(
    not os.environ.get("DSY_CLUSTER_LOCK_HELD"), reason="needs the running cluster and its lock"
)
def test_the_live_stack_reads_back_the_annotations(tmp_path):
    """Needs the Grafana of `DSY_OBS=on just up`, under the cluster lock:
    `flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1 scripts/test.sh --tier cluster
    packages/loadgen`."""
    if not _stack_on():
        pytest.skip("the observability stack is off")
    from dsy_clusterkit import state_dir

    credential = (state_dir() / "grafana.credential").read_text().strip()
    stamp = datetime.now(UTC).strftime("%H%M%S")
    run = {"run_id": f"k2-{stamp}", "points": ["p1"]}
    # Grafana lists annotations newest first, so one stamped at the fake clock's 1970 time falls
    # outside the newest 20 once a real run has annotated the stack.
    watcher, _, warnings, _ = observer(
        tmp_path,
        unreachable(),
        Annotator(),
        clock=SystemClock(),
        p={"mode": "off"},
        g={"mode": "auto"},
    )
    watcher.before_run(run)
    watcher.after_run(run)
    call = urllib.request.Request(
        "http://127.0.0.1:13000/api/annotations?tags=load&limit=20",
        headers={
            "Authorization": "Basic " + base64.b64encode(f"admin:{credential}".encode()).decode()
        },
    )
    texts = [a["text"] for a in json.loads(urllib.request.urlopen(call, timeout=5).read())]
    assert any(run["run_id"] in t for t in texts) and warnings == []
