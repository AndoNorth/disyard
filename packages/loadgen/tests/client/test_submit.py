"""The submit client against the fake dispatch API: the ledger it writes, uploads, back-off, the
error-line path and the resume of a run."""

import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from collections import Counter

import dsy_keys
import pytest
from dsy_loadgen.cli import main
from dsy_loadgen.client import Changed, batch_key, execute, is_faulty
from dsy_loadgen.ledger import RunDir, read
from dsy_loadgen.testing import FakeApi

from .conftest import scenario

RUN = "r1"
BIG = 100_000
# Every run here turns its observers off, so it reaches for no cluster's Prometheus or Grafana.
OBSERVERS_OFF = "observers: {prometheus: {mode: off}, grafana: {mode: off}}\n"


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path / "state"))
    return tmp_path / "state"


def run(sc, api, run_id=RUN, **kwargs):
    kwargs.setdefault("backoff_s", (0.01,) * 5)
    return execute(sc, run_id, api.dispatch_endpoint, RunDir(run_id), **kwargs)


def lines_of(run_id=RUN):
    return read(RunDir(run_id).ledger)[0]


def of_kind(lines, kind):
    return [line for line in lines if line.kind == kind]


def test_a_100k_call_writes_an_entry_line_per_job_with_the_job_id_of_its_key(state):
    sc = scenario(jobs=BIG)
    with FakeApi() as api:
        result = run(sc, api)
        assert api.calls["submit"] == 1
    assert result.unresolved == []
    lines = lines_of()
    entries = of_kind(lines, "entry")
    assert len(entries) == BIG
    key = batch_key("t", RUN, 0)
    assert [e.index for e in entries] == list(range(BIG))
    assert all(e.outcome == "accepted" and e.key == f"{key}/{e.index}" for e in entries)
    assert all(e.job_id == dsy_keys.job_id("acme", f"{key}/{e.index}") for e in entries)
    (call,) = of_kind(lines, "call")
    assert call.outcome == "answered"


def test_the_run_line_and_scenario_copy_precede_the_first_request(state):
    sc = scenario(jobs=3)
    with FakeApi() as api:
        run(sc, api)
    lines = lines_of()
    assert [line.kind for line in lines[:2]] == ["run", "request"]
    run_line, request = lines[:2]
    scenario_bytes = RunDir(RUN).scenario.read_bytes()
    assert run_line.scenario_sha256 == hashlib.sha256(scenario_bytes).hexdigest()
    assert request.job_base == 0
    assert request.template_sha256 in run_line.templates
    assert request.batch_id == dsy_keys.batch_id("acme", request.batch_key)


def test_each_call_records_the_job_base_of_its_index_0(state):
    arrival = {"kind": "steady", "rate_per_s": 500, "entries_per_call": 4, "process": "fixed"}
    sc = scenario(jobs=10, arrival=arrival)
    with FakeApi() as api:
        run(sc, api)
        seeds = sorted(j.seed for j in api._jobs.values())
    requests = of_kind(lines_of(), "request")
    assert sorted(r.job_base for r in requests) == [0, 4, 8]
    assert len(seeds) == 10 == len(set(seeds))


def test_a_source_bundle_is_uploaded_once_before_a_batch_refers_to_it(state):
    arrival = {"kind": "steady", "rate_per_s": 500, "entries_per_call": 1, "process": "fixed"}
    sc = scenario(jobs=4, arrival=arrival)
    with FakeApi() as api:
        run(sc, api)
        assert api.calls["upload"] == 1
        template = api.headers[0].template
        source = next(t for t in template["tasks"].values() if t["type"] == "compile")
        assert api.store.get(source["params"]["source"]["uri"]) is not None
        assert {
            h.template["tasks"]["c0-build"]["params"]["source"]["uri"] for h in api.headers
        } == {source["params"]["source"]["uri"]}


def test_each_bundle_variant_is_uploaded_and_calls_use_them_in_turn(state):
    shape = {"name": "echo", "aggregate": "digest_list", "bundle": {"variants": 2}}
    sc = scenario(jobs=4, shapes=[shape])
    with FakeApi() as api:
        run(sc, api)
        assert api.calls["upload"] == 2
    requests = of_kind(lines_of(), "request")
    assert len({r.source_sha256[0] for r in requests}) == 2


def test_a_faulty_call_names_an_entry_with_no_run_class():
    assert [is_faulty(n, 0.25) for n in range(8)] == [False, False, False, True] * 2
    assert not any(is_faulty(n, 0) for n in range(50))
    assert all(is_faulty(n, 1) for n in range(50))


def test_too_many_calls_is_backed_off_and_the_call_goes_again(state):
    sc = scenario(jobs=5)
    with FakeApi() as api:
        api.fail("submit", "TOO_MANY_CALLS", times=2)
        result = run(sc, api)
        assert api.calls["submit"] == 3
    assert result.unresolved == []
    lines = lines_of()
    calls = of_kind(lines, "call")
    assert [(c.outcome, c.reason) for c in calls] == [
        ("refused", "TOO_MANY_CALLS"),
        ("refused", "TOO_MANY_CALLS"),
        ("answered", None),
    ]
    assert calls[0].http_status in (429, 503)
    assert [r.call_id for r in of_kind(lines, "request")] == ["0", "0.1", "0.2"]
    assert len(of_kind(lines, "entry")) == 5


def test_a_call_refused_for_too_many_calls_gives_up_after_the_back_off_runs_out(state):
    from dsy_loadgen.client import ClientError

    sc = scenario(jobs=2)
    with FakeApi() as api:
        api.fail("submit", "TOO_MANY_CALLS", times=None)
        with pytest.raises(ClientError, match="TOO_MANY_CALLS"):
            run(sc, api, backoff_s=(0.0, 0.0))
        assert api.calls["submit"] == 3


def test_a_refusal_that_waiting_does_not_cure_stops_the_run_at_once(state):
    from dsy_loadgen.client import ClientError

    sc = scenario(jobs=2)
    with FakeApi() as api:
        api.fail("submit", "HEADER_TOO_LARGE")
        with pytest.raises(
            ClientError, match="HEADER_TOO_LARGE after 1 attempts: scripted failure"
        ):
            run(sc, api)
        assert api.calls["submit"] == 1
    assert of_kind(lines_of(), "call")[0].outcome == "refused"


def test_an_error_line_ends_the_call_and_it_is_sent_once_more(state):
    sc = scenario(jobs=10)
    with FakeApi() as api:
        api.fail("submit", "IDLE_TIMEOUT", after_entries=4)
        result = run(sc, api)
        assert api.calls["submit"] == 2
    assert result.unresolved == []
    lines = lines_of()
    calls = of_kind(lines, "call")
    assert [(c.call_id, c.outcome, c.reason) for c in calls] == [
        ("0", "ended", "IDLE_TIMEOUT"),
        ("0.1", "answered", None),
    ]
    by_call = Counter((e.call_id, e.outcome) for e in of_kind(lines, "entry"))
    assert by_call == {("0", "accepted"): 4, ("0.1", "duplicate"): 4, ("0.1", "accepted"): 6}
    ids = {e.index: e.job_id for e in of_kind(lines, "entry")}
    assert len(ids) == 10


def test_a_call_that_ends_twice_is_left_unresolved_and_the_run_goes_on(state):
    sc = scenario(jobs=3)
    with FakeApi() as api:
        api.fail("submit", "IDLE_TIMEOUT", after_entries=1, times=2)
        result = run(sc, api)
        assert api.calls["submit"] == 2
    assert result.unresolved == [0]


def test_a_connection_that_drops_is_an_ended_call_with_no_error_line(state):
    sc = scenario(jobs=6)
    with FakeApi() as api:
        api.fail("submit", drop=True, after_entries=2)
        result = run(sc, api)
    assert result.unresolved == []
    calls = of_kind(lines_of(), "call")
    assert [(c.outcome, c.reason) for c in calls] == [
        ("ended", "CONNECTION_LOST"),
        ("answered", None),
    ]


# Resume.


def test_a_resume_skips_a_call_with_an_answer_for_every_index(state):
    arrival = {"kind": "steady", "rate_per_s": 500, "entries_per_call": 5, "process": "fixed"}
    sc = scenario(jobs=10, arrival=arrival)
    with FakeApi() as api:
        run(sc, api)
        before = len(lines_of())
        run(sc, api, resume=True)
        assert api.calls["submit"] == 2
        assert api.calls["upload"] == 1
    lines = lines_of()
    assert [x.kind for x in lines[before:]] == ["note"]
    assert "2 calls answered in full are skipped, 0 are sent" in lines[-1].text


def test_a_resume_sends_a_call_with_an_unanswered_index_whole_with_its_recorded_span(state):
    sc = scenario(jobs=10)
    with FakeApi() as api:
        api.fail("submit", "IDLE_TIMEOUT", after_entries=4, times=2)
        run(sc, api)
        assert [c.outcome for c in of_kind(lines_of(), "call")] == ["ended", "ended"]
        run(sc, api, resume=True)
        assert api.calls["submit"] == 3
        assert len(api._jobs) == 10
    lines = lines_of()
    resent = [r for r in of_kind(lines, "request") if r.call_id == "0.2"]
    assert [(r.first_index, r.last_index, r.entries) for r in resent] == [(0, 9, 10)]
    final = {}
    for e in of_kind(lines, "entry"):
        final[e.index] = e
    assert sorted(final) == list(range(10))
    assert len({e.job_id for e in final.values()}) == 10


def test_a_resume_sends_the_calls_that_were_never_requested(state):
    arrival = {"kind": "steady", "rate_per_s": 1000, "entries_per_call": 5, "process": "fixed"}
    sc = scenario(jobs=15, arrival=arrival)
    with FakeApi() as api:
        run(sc, api)
        ledger = RunDir(RUN).ledger
        kept = [
            line
            for line in ledger.read_text().splitlines(keepends=True)
            if '"call_index":2' not in line and "-2/" not in line
        ]
        ledger.write_text("".join(kept))
        # The call of batch -2 left no trace, as when the client died before sending it.
        run(sc, api, resume=True)
        assert api.calls["submit"] == 4
    assert len({e.index for e in of_kind(lines_of(), "entry") if e.batch_key.endswith("-2")}) == 5


def test_a_resume_refuses_when_the_scenario_differs(state):
    sc = scenario(jobs=4)
    with FakeApi() as api:
        run(sc, api)
        with pytest.raises(Changed, match="scenario"):
            run(scenario(jobs=5), api, resume=True)
        assert api.calls["submit"] == 1


def test_a_resume_refuses_when_a_template_differs(state, monkeypatch):
    sc = scenario(jobs=4)
    with FakeApi() as api:
        run(sc, api)
        monkeypatch.setattr(
            "dsy_loadgen.client.template",
            lambda shape: {"schema": "urn:dsy:schema:job:1.0", "tasks": {}, "changed": True},
        )
        with pytest.raises(Changed, match="template"):
            run(sc, api, resume=True)
        assert api.calls["submit"] == 1


def test_run_resume_exits_2_when_the_scenario_file_changed(state, tmp_path, capsys):
    path = tmp_path / "s.yaml"
    text = (
        "schema: urn:dsy:schema:load:1.0\nname: t\nseed: 1\n"
        "tenants: [{name: acme, shape: echo}]\nshapes: [{name: echo}]\n"
        "arrival: {kind: burst}\njobs: 4\n" + OBSERVERS_OFF
    )
    path.write_text(text)
    with FakeApi() as api:
        assert main(["run", str(path), "--run-id", RUN, "--endpoint", api.dispatch_endpoint]) == 0
        path.write_text(text.replace("jobs: 4", "jobs: 5"))
        argv = ["run", str(path), "--resume", RUN, "--endpoint", api.dispatch_endpoint]
        assert main(argv) == 2
        assert "reason: scenario-changed" in capsys.readouterr().err
        assert main(["run", "--resume", RUN, "--endpoint", api.dispatch_endpoint]) == 0


def test_run_refuses_a_run_id_that_exists_and_an_endpoint_that_is_down(state, tmp_path, capsys):
    path = tmp_path / "s.yaml"
    path.write_text(
        "schema: urn:dsy:schema:load:1.0\nname: t\nseed: 1\n"
        "tenants: [{name: acme, shape: echo}]\nshapes: [{name: echo}]\n"
        "arrival: {kind: burst}\njobs: 2\n" + OBSERVERS_OFF
    )
    with FakeApi() as api:
        base = ["run", str(path), "--run-id", RUN, "--endpoint", api.dispatch_endpoint]
        assert main(base) == 0
        assert main(base) == 2
        api.ready = False
        assert main([*base[:3], "r2", *base[4:]]) == 4
    assert main(["run", str(path), "--run-id", "r3", "--endpoint", "127.0.0.1:1"]) == 4
    assert main(["run", str(tmp_path / "missing.yaml")]) == 2


def test_run_exits_1_on_a_scenario_that_does_not_validate(state, tmp_path, capsys):
    path = tmp_path / "s.yaml"
    path.write_text("name: t\n")
    assert main(["run", str(path)]) == 1
    assert "reason: schema-violation" in capsys.readouterr().err


# Observer hooks.


def test_the_observer_hooks_are_called_around_the_run(state):
    seen = []

    class Hooks:
        def before_run(self, run):
            seen.append(("before", run["run_id"], run["kind"]))

        def after_run(self, run):
            seen.append(("after", run["run_id"], run["kind"]))

        def on_control(self, control):
            raise AssertionError

        def close(self):
            seen.append(("close",))

    with FakeApi() as api:
        run(scenario(jobs=2), api, observe=lambda _: Hooks())
    assert seen == [("before", RUN, "run"), ("after", RUN, "run"), ("close",)]


# Hold-depth through the client.


def test_hold_depth_sends_every_job_through_the_client(state):
    arrival = {"kind": "hold-depth", "k": 20, "headroom": 5, "poll_s": 0.01, "max_call": 10}
    sc = scenario(jobs=60, arrival=arrival)
    with FakeApi() as api:
        api.set_depth("acme", [{}])
        run(sc, api)
        assert len(api._jobs) == 60
    requests = of_kind(lines_of(), "request")
    assert sum(r.entries for r in requests) == 60
    assert all(r.entries <= 10 for r in requests)


# Memory and the kill.

SCRIPT = """
import sys
from dsy_loadgen.cli import main

def hwm():
    for line in open("/proc/self/status"):
        if line.startswith("VmHWM:"):
            return int(line.split()[1]) / 1024

base = hwm()
code = main(sys.argv[1:])
print(f"peak_above_baseline_mib={hwm() - base:.1f}")
sys.exit(code)
"""

BURST_100K = (
    "schema: urn:dsy:schema:load:1.0\nname: big\nseed: 5\n"
    "tenants: [{name: acme, shape: echo}]\nshapes: [{name: echo}]\n"
    "arrival: {kind: burst}\njobs: 100000\n" + OBSERVERS_OFF
)


def child_env(state):
    return {**os.environ, "DSY_LOAD_STATE": str(state)}


def test_a_body_of_100k_entries_is_sent_line_by_line_within_100_mib(state, tmp_path):
    path = tmp_path / "big.yaml"
    path.write_text(BURST_100K)
    with FakeApi(null=True) as api:
        done = subprocess.run(
            [sys.executable, "-c", SCRIPT, "run", str(path), "--run-id", "mem",
             "--endpoint", api.dispatch_endpoint],
            capture_output=True, text=True, env=child_env(state), timeout=600,
        )  # fmt: skip
    assert done.returncode == 0, done.stderr
    peak = float(done.stdout.rsplit("peak_above_baseline_mib=", 1)[1])
    print(f"peak_above_baseline_mib={peak}")
    assert peak <= 100
    assert len(of_kind(lines_of("mem"), "entry")) == BIG


def test_a_client_killed_after_40k_answers_is_resumed_to_100k_without_a_second_job(state, tmp_path):
    path = tmp_path / "big.yaml"
    path.write_text(BURST_100K)
    argv = ["run", str(path), "--run-id", "k1"]
    with FakeApi() as api:
        endpoint = ["--endpoint", api.dispatch_endpoint]
        child = subprocess.Popen(
            [sys.executable, "-m", "dsy_loadgen", *argv, *endpoint],
            env=child_env(state), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        )  # fmt: skip
        ledger = RunDir("k1").ledger
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            if ledger.exists() and ledger.read_bytes().count(b'"kind":"entry"') >= 40_000:
                break
            time.sleep(0.05)
        child.send_signal(signal.SIGKILL)
        child.wait()
        committed = -1
        while committed != len(api._jobs):
            committed = len(api._jobs)
            time.sleep(0.5)
        assert child.returncode == -signal.SIGKILL
        # The server reads on until the connection closes, so it can hold a few more than 40,000.
        assert 40_000 <= committed < BIG
        before = len(of_kind(read(ledger)[0], "entry"))
        assert before <= committed
        resume = subprocess.run(
            [sys.executable, "-m", "dsy_loadgen", "run", "--resume", "k1", *endpoint],
            env=child_env(state), capture_output=True, text=True, timeout=600,
        )  # fmt: skip
        assert resume.returncode == 0, resume.stderr
        assert len(api._jobs) == BIG
    entries = of_kind(read(ledger)[0], "entry")
    latest = {}
    for entry in entries:
        latest.setdefault(entry.index, []).append(entry)
    assert sorted(latest) == list(range(BIG))
    ids = {index: {e.job_id for e in each} for index, each in latest.items()}
    assert all(len(v) == 1 for v in ids.values())
    resumed = [e for e in entries if e.call_id != "0"]
    assert len(resumed) == BIG
    outcomes = Counter(e.outcome for e in resumed)
    assert outcomes == {"duplicate": committed, "accepted": BIG - committed}
    assert committed >= 40_000


STEADY = (
    "schema: urn:dsy:schema:load:1.0\nname: steady\nseed: 5\n"
    "tenants: [{name: acme, shape: echo}]\nshapes: [{name: echo}]\n"
    "arrival: {kind: steady, rate_per_s: 6, entries_per_call: 3, process: fixed,"
    " calls_in_flight: 2}\n"
    "jobs: 3000\n" + OBSERVERS_OFF
)


def test_a_run_stopped_by_sigterm_leaves_no_call_unknown_or_duplicated(state, tmp_path):
    """The soak and the platform row end a load that is still sending with SIGTERM, then reconcile
    its ledger, where a call the stop cut counts as unknown and its batch as duplicated."""
    path = tmp_path / "steady.yaml"
    path.write_text(STEADY)
    with FakeApi(latency_s=0.3) as api:
        child = subprocess.Popen(
            [sys.executable, "-m", "dsy_loadgen", "run", str(path), "--run-id", "stop",
             "--endpoint", api.dispatch_endpoint],
            env=child_env(state), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )  # fmt: skip
        try:
            ledger = RunDir("stop").ledger
            deadline = time.monotonic() + 60
            while not (ledger.exists() and ledger.read_bytes().count(b'"kind":"request"') >= 10):
                assert time.monotonic() < deadline and child.poll() is None, "10 calls never went"
                time.sleep(0.02)
            child.send_signal(signal.SIGTERM)
            # The 1,000 calls of the scenario take 167 s, so a run that kept sending fails here.
            output, _ = child.communicate(timeout=10)
        finally:
            child.kill()
        reconciled = main(["reconcile", "stop", "--control-endpoint", api.control_endpoint])
    counts = json.loads((RunDir("stop").path / "reconcile.json").read_text())["counts"]
    assert (counts["unknown"], counts["duplicated"], reconciled) == (0, 0, 0), counts
    lines = lines_of("stop")
    answered = {c.call_id for c in of_kind(lines, "call") if c.outcome == "answered"}
    assert answered == {r.call_id for r in of_kind(lines, "request")}
    assert (child.returncode, output.strip()) == (
        0,
        f"run stop: {len(answered)} calls sent, stopped by SIGTERM",
    )


def test_a_connection_that_drops_before_any_response_is_an_ended_call_not_a_refusal(state):
    """The soak's shakedown of 2026-12-25 lost its steady load to a pydantic error when the
    database outage cut a call before the dispatch API answered (status 0)."""
    sc = scenario(jobs=6)
    with FakeApi() as api:
        api.fail("submit", drop=True, after_entries=0)
        result = run(sc, api)
    assert result.unresolved == []
    first = of_kind(lines_of(), "call")[0]
    assert (first.outcome, first.reason, first.http_status) == ("ended", "CONNECTION_LOST", None)
