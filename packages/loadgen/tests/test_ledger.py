"""The ledger writes a request before its call is sent, survives a kill mid-line, and reads
back by line and by batch."""

import hashlib
import signal
import subprocess
import sys
import textwrap
import time
from datetime import UTC, datetime

import pytest
from dsy_loadgen.ledger import (
    LedgerError,
    LedgerWriter,
    RunDir,
    batches,
    read,
    state_dir,
)
from dsy_loadgen.models import CallLine, EntryLine, NoteLine, RequestLine, RunLine

TS = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
SHA = "a" * 64
JOB = "0190a000-0000-7000-8000-{:012d}"


def request(call_id="c0", batch_key="b0", **fields) -> RequestLine:
    return RequestLine(
        kind="request", ts=TS, run_id="r", call_id=call_id, group="g", call_index=0,
        batch_key=batch_key, tenant="acme", entries=2, first_index=0, last_index=1, job_base=0,
        template_sha256=SHA, priority_class="standard", job_class="short", planned_at=0,
        sent_at=5, **fields,
    )  # fmt: skip


def entry(index, call_id="c0", batch_key="b0") -> EntryLine:
    return EntryLine(
        kind="entry", ts=TS, run_id="r", call_id=call_id, batch_key=batch_key, index=index,
        key=f"{batch_key}/{index}", job_id=JOB.format(index), outcome="accepted",
    )  # fmt: skip


def call(call_id="c0") -> CallLine:
    return CallLine(kind="call", ts=TS, run_id="r", call_id=call_id, outcome="answered")


def note(text="n") -> NoteLine:
    return NoteLine(kind="note", ts=TS, run_id="r", text=text)


class Recorder:
    """A file object and a socket that log their operations in one shared order."""

    def __init__(self, events: list[str]):
        self.events = events
        self.data = b""

    def write(self, data: bytes) -> int:
        self.events.append("write")
        self.data += data
        return len(data)

    def flush(self) -> None:
        self.events.append("flush")

    def close(self) -> None:
        self.events.append("close")

    def send(self, data: bytes) -> None:
        self.events.append("send")


def test_a_request_line_is_flushed_before_the_first_byte_of_its_call_is_sent():
    events: list[str] = []
    file, socket = Recorder(events), Recorder(events)
    with LedgerWriter(file, interval_s=3600) as writer:
        writer.append(request())
        socket.send(b"POST /v1/tenants/acme/batches")
        writer.append(entry(0))
    assert events[:3] == ["write", "flush", "send"]


def test_a_run_line_is_flushed_at_once_and_an_entry_line_waits_for_the_interval():
    events: list[str] = []
    with LedgerWriter(Recorder(events), interval_s=3600) as writer:
        run = RunLine(
            kind="run", ts=TS, run_id="r", scenario="s", scenario_sha256=SHA, templates=[SHA],
            seed=1, api_contract=3, endpoint="127.0.0.1:18081", started=TS,
        )  # fmt: skip
        writer.append(run)
        assert events == ["write", "flush"]
        writer.append(entry(0))
        assert events == ["write", "flush", "write"]
    assert events[-2:] == ["flush", "close"]


def test_a_line_that_is_not_a_request_is_flushed_within_the_interval():
    events: list[str] = []
    with LedgerWriter(Recorder(events), interval_s=0.05) as writer:
        writer.append(entry(0))
        deadline = time.monotonic() + 5
        while "flush" not in events and time.monotonic() < deadline:
            time.sleep(0.01)
        assert events[:2] == ["write", "flush"]


def test_the_lines_read_back_in_order(tmp_path):
    path = tmp_path / "ledger.jsonl"
    with LedgerWriter.open(path) as writer:
        for line in (request(), entry(0), entry(1), call(), note()):
            writer.append(line)
    lines, truncated = read(path)
    assert [line.kind for line in lines] == ["request", "entry", "entry", "call", "note"]
    assert truncated is None


@pytest.mark.parametrize("cut", range(1, 90, 7))
def test_a_last_line_cut_anywhere_is_reported_and_the_complete_lines_are_read(tmp_path, cut):
    path = tmp_path / "ledger.jsonl"
    with LedgerWriter.open(path) as writer:
        writer.append(request())
        writer.append(entry(0))
    data = path.read_bytes()
    last = data.rstrip(b"\n").rsplit(b"\n", 1)[1]
    path.write_bytes(data[: len(data) - len(last) - 1] + last[: min(cut, len(last) - 2)])
    lines, truncated = read(path)
    assert [line.kind for line in lines] == ["request"]
    assert truncated is not None and last.decode().startswith(truncated)


def test_a_last_line_missing_only_its_newline_is_a_complete_line(tmp_path):
    path = tmp_path / "ledger.jsonl"
    path.write_text(note().model_dump_json(exclude_none=True))
    lines, truncated = read(path)
    assert [line.kind for line in lines] == ["note"] and truncated is None


def test_a_line_that_is_not_the_last_and_does_not_parse_is_an_error(tmp_path):
    path = tmp_path / "ledger.jsonl"
    path.write_text('{"kind": "note"\n' + note().model_dump_json() + "\n")
    with pytest.raises(LedgerError):
        read(path)


def test_a_damaged_last_line_that_ends_in_a_newline_is_an_error(tmp_path):
    path = tmp_path / "ledger.jsonl"
    path.write_text(note().model_dump_json() + '\n{"kind": "note"\n')
    with pytest.raises(LedgerError):
        read(path)


def test_a_ledger_written_then_killed_mid_line_reads_back_every_complete_line(tmp_path):
    path = tmp_path / "ledger.jsonl"
    script = textwrap.dedent(f"""
        import os, signal
        from datetime import UTC, datetime
        from pathlib import Path
        from dsy_loadgen.ledger import LedgerWriter
        from dsy_loadgen.models import NoteLine

        def note(i):
            ts = datetime(2026, 11, 30, tzinfo=UTC)
            return NoteLine(kind="note", ts=ts, run_id="r", text=f"n{{i}}")

        writer = LedgerWriter.open(Path({str(path)!r}))
        for i in range(50):
            writer.append(note(i))
        writer.flush()
        os.write(writer._file.fileno(), note(50).model_dump_json().encode()[:40])
        os.kill(os.getpid(), signal.SIGKILL)
    """)
    result = subprocess.run([sys.executable, "-c", script])
    assert result.returncode == -signal.SIGKILL
    lines, truncated = read(path)
    assert [line.text for line in lines] == [f"n{i}" for i in range(50)]
    assert truncated is not None and truncated.startswith('{"ts":')


def test_batches_group_requests_calls_and_entries_by_batch_key(tmp_path):
    lines = [
        request("c0", "b0"), request("c1", "b1"), entry(0, "c0", "b0"), entry(0, "c1", "b1"),
        call("c1"), entry(1, "c0", "b0"), request("c2", "b0"), call("c2"), note(),
    ]  # fmt: skip
    found = list(batches(lines))
    assert [b.batch_key for b in found] == ["b0", "b1"]
    assert [r.call_id for r in found[0].requests] == ["c0", "c2"]
    assert [e.index for e in found[0].entries] == [0, 1]
    assert [c.call_id for c in found[0].calls] == ["c2"]
    assert [c.call_id for c in found[1].calls] == ["c1"]


def test_the_state_directory_follows_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path / "a"))
    assert state_dir() == tmp_path / "a"
    monkeypatch.delenv("DSY_LOAD_STATE")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "x"))
    assert state_dir() == tmp_path / "x/dsy-load"


def test_the_scenario_copy_is_written_once_and_a_changed_scenario_is_refused(tmp_path):
    run = RunDir("r1", tmp_path).create()
    digest = run.write_scenario({"name": "s", "seed": 1})
    assert run.scenario.exists() and len(digest) == 64
    assert run.write_scenario({"seed": 1, "name": "s"}) == digest
    with pytest.raises(LedgerError):
        run.write_scenario({"name": "s", "seed": 2})


def test_a_sampled_id_file_has_one_id_per_line_and_its_sha256(tmp_path):
    run = RunDir("r1", tmp_path)
    relative, digest = run.write_ids(3, ["a", "b"])
    assert relative == "controls/3.ids"
    assert (run.path / relative).read_text() == "a\nb\n"
    assert digest == hashlib.sha256(b"a\nb\n").hexdigest()
