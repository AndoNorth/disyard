"""`summary` is computed from the ledger alone and validates against its schema."""

import json
import math
import socket
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from dsy_loadgen.cli import main
from dsy_loadgen.ledger import RunDir
from dsy_loadgen.models import CallLine, EntryLine, ObservationLine, RequestLine, RunLine
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[4]
SCHEMA = json.loads((ROOT / "contracts/load/summary.schema.json").read_text())
T0 = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
SHA = "a" * 64
JOB = "0190a000-0000-7000-8000-{:012d}"


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path))


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("summary touched the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def write(run_id: str, lines: list) -> None:
    directory = RunDir(run_id).create()
    directory.ledger.write_text("".join(x.model_dump_json(exclude_none=True) + "\n" for x in lines))


def run_line(run_id: str) -> RunLine:
    return RunLine(
        kind="run", ts=T0, run_id=run_id, scenario="s", scenario_sha256=SHA, templates=[SHA],
        seed=7, api_contract=3, endpoint="127.0.0.1:1", started=T0,
    )  # fmt: skip


def call_lines(run_id: str, n: int, per_call: int, duration_s: float, tenant="acme") -> list:
    """One request, its entries and its end, the call lasting `duration_s`."""
    start = T0 + timedelta(seconds=n)
    request = RequestLine(
        kind="request", ts=start, run_id=run_id, call_id=f"c{n}", group="g", call_index=n,
        batch_key=f"b{n}", tenant=tenant, entries=per_call, first_index=0, last_index=per_call - 1,
        job_base=n * per_call, template_sha256=SHA, priority_class="standard", job_class="short",
        planned_at=0, sent_at=n * 1_000,
    )  # fmt: skip
    entries = [
        EntryLine(
            kind="entry", ts=start + timedelta(seconds=duration_s), run_id=run_id,
            call_id=f"c{n}", batch_key=f"b{n}", index=i, key=f"b{n}/{i}",
            job_id=JOB.format(n * per_call + i), outcome="accepted",
        )
        for i in range(per_call)
    ]  # fmt: skip
    end = CallLine(
        kind="call",
        ts=start + timedelta(seconds=duration_s),
        run_id=run_id,
        call_id=f"c{n}",
        outcome="answered",
    )
    return [request, *entries, end]


def nearest_rank(values: list[float], q: float) -> float:
    ranked = sorted(values)
    return ranked[math.ceil(q * len(ranked)) - 1]


def run_json(run_id: str, capsys) -> dict:
    assert main(["summary", run_id, "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert not list(Draft202012Validator(SCHEMA).iter_errors(document))
    return document


def test_the_submit_duration_percentiles_over_10000_entries_equal_the_ledger_values(capsys):
    durations = [0.01 * ((n * 37) % 100 + 1) for n in range(100)]
    lines = [run_line("big")]
    for n, duration in enumerate(durations):
        lines += call_lines("big", n, 100, duration)
    write("big", lines)
    out = run_json("big", capsys)
    assert out["entries"] == 10_000
    assert out["calls"] == 100
    dist = out["submit_duration_s"]
    assert dist["count"] == 100
    for name, q in (("p50", 0.5), ("p90", 0.9), ("p99", 0.99)):
        assert dist[name] == pytest.approx(nearest_rank(durations, q))
    assert dist["max"] == pytest.approx(max(durations))
    assert out["header"]["scenario"] == "s"


def test_counts_by_outcome_and_reason(capsys):
    lines = [run_line("mix"), *call_lines("mix", 0, 3, 1.0)]
    lines[2] = lines[2].model_copy(update={"outcome": "duplicate"})
    lines[3] = lines[3].model_copy(update={"outcome": "rejected", "reason": "INVALID_PARAMS"})
    write("mix", lines)
    out = run_json("mix", capsys)
    assert (out["accepted"], out["duplicate"], out["rejected"]) == (1, 1, 1)
    assert out["rejected_by_reason"] == {"INVALID_PARAMS": 1}
    assert out["entries_per_s"]["p50"] == pytest.approx(3.0)


def job_line(run_id: str, number: int, latency_s: float | None) -> ObservationLine:
    done = latency_s is not None
    return ObservationLine(
        kind="observation", ts=T0, run_id=run_id, name="job", job_id=JOB.format(number),
        status="succeeded" if done else "running", created_at=T0,
        terminal_at=T0 + timedelta(seconds=latency_s) if done else None,
    )  # fmt: skip


def test_summary_makes_no_network_call_and_prints_latency_of_the_jobs_it_has(no_network, capsys):
    lines = [run_line("lat"), *call_lines("lat", 0, 100, 1.0)]
    latencies = [float(n + 1) for n in range(50)]
    lines += [job_line("lat", n, v) for n, v in enumerate(latencies)]
    lines += [job_line("lat", n, None) for n in range(50, 100)]
    write("lat", lines)
    out = run_json("lat", capsys)
    dist = out["job_latency_s"]
    assert dist["count"] == 50
    assert dist["p50"] == nearest_rank(latencies, 0.5)
    assert dist["max"] == 50.0
    assert main(["summary", "lat"]) == 0
    assert "job latency (s)" in capsys.readouterr().out


def test_a_ledger_with_no_job_line_prints_no_latency_and_exits_0(capsys):
    write("nojob", [run_line("nojob"), *call_lines("nojob", 0, 2, 1.0)])
    assert "job_latency_s" not in run_json("nojob", capsys)
    assert main(["summary", "nojob"]) == 0
    assert "job latency" not in capsys.readouterr().out


def test_a_ledger_with_no_entry_lines_prints_zero_counts(capsys):
    write("empty", [run_line("empty")])
    out = run_json("empty", capsys)
    assert (out["calls"], out["entries"], out["accepted"]) == (0, 0, 0)
    assert out["submit_duration_s"] == {"count": 0}
    assert main(["summary", "empty"]) == 0
    assert "entries     0" in capsys.readouterr().out


def test_a_ledger_with_no_lines_at_all_exits_0(capsys):
    write("blank", [])
    assert main(["summary", "blank"]) == 0
    assert "calls       0" in capsys.readouterr().out


def test_a_cut_last_line_is_reported_and_the_rest_summarised(capsys):
    write("cut", [run_line("cut"), *call_lines("cut", 0, 2, 1.0)])
    with RunDir("cut").ledger.open("a") as out:
        out.write('{"kind":"entry","ts"')
    assert main(["summary", "cut", "--json"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["entries"] == 2
    assert "cut" in captured.err


def test_a_missing_run_is_a_usage_error(capsys):
    assert main(["summary", "nosuch"]) == 2
    assert "no ledger" in capsys.readouterr().err
