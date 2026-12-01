"""`status` reads one batch per call, sums to the accepted count, and logs job changes."""

import json
from datetime import UTC, datetime

import pytest
from dsy_loadgen.cli import main
from dsy_loadgen.http import request, stream
from dsy_loadgen.ledger import RunDir, read
from dsy_loadgen.models import CallLine, EntryLine, RequestLine, RunLine
from dsy_loadgen.testing import FakeApi

from .conftest import request_line

TS = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
SHA = "a" * 64
TEMPLATE = {"schema": "urn:dsy:schema:job:1.0", "tasks": {}}


@pytest.fixture
def api():
    with FakeApi() as fake:
        yield fake


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path))


def submit_run(api: FakeApi, run_id: str, calls: int = 3, per_call: int = 4) -> RunDir:
    """Submits `calls` batches to the fake and writes the ledger a client would have."""
    directory = RunDir(run_id).create()
    lines = [
        RunLine(
            kind="run", ts=TS, run_id=run_id, scenario="s", scenario_sha256=SHA, templates=[SHA],
            seed=1, api_contract=3, endpoint=api.dispatch_endpoint, started=TS,
        )
    ]  # fmt: skip
    for n in range(calls):
        key = f"s-{run_id}-{n}"
        body = [json.dumps({"batch_key": key, "template": TEMPLATE}).encode() + b"\n"]
        body += [
            json.dumps({"index": i, "seed": i, "parameters": {}}).encode() + b"\n"
            for i in range(per_call)
        ]
        answers = stream(f"{api.dispatch_url}/v1/tenants/acme/batches", body)
        lines.append(
            RequestLine(
                kind="request", ts=TS, run_id=run_id, call_id=f"c{n}", group="g", call_index=n,
                batch_key=key, tenant="acme", entries=per_call, first_index=0,
                last_index=per_call - 1, job_base=n * per_call, template_sha256=SHA,
                priority_class="standard", job_class="short", planned_at=0, sent_at=0,
            )
        )  # fmt: skip
        lines += [
            EntryLine(
                kind="entry", ts=TS, run_id=run_id, call_id=f"c{n}", batch_key=key,
                index=a["index"], key=f"{key}/{a['index']}", job_id=a["job_id"],
                outcome=a["outcome"],
            )
            for a in answers
            if "index" in a
        ]  # fmt: skip
        lines.append(
            CallLine(kind="call", ts=TS, run_id=run_id, call_id=f"c{n}", outcome="answered")
        )
    with directory.ledger.open("w") as out:
        for line in lines:
            out.write(line.model_dump_json(exclude_none=True) + "\n")
    return directory


def test_the_counts_sum_to_the_accepted_count_with_one_batch_read_per_call(api, capsys):
    submit_run(api, "r1", calls=3, per_call=4)
    jobs = api.jobs_of("acme", "s-r1-0")
    api.set_status("acme", jobs[0].job_id, "succeeded")
    api.set_status("acme", jobs[1].job_id, "running")
    api.calls.clear()
    assert main(["status", "r1", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["accepted"] == 12
    assert sum(out["counts"].values()) == 12
    assert out["counts"] == {"accepted": 10, "running": 1, "succeeded": 1}
    assert api.calls["batch"] == 3
    assert api.calls["jobs"] == 0
    assert out["depth"]["acme"] == {"standard": {"short": 10}}
    assert api.calls["depth"] == 1
    assert out["oldest_non_terminal_s"] > 0


def test_the_table_lists_the_counts(api, capsys):
    submit_run(api, "r2", calls=1, per_call=2)
    assert main(["status", "r2"]) == 0
    out = capsys.readouterr().out
    assert "accepted    2" in out
    assert "depth acme" in out


def test_jobs_logs_one_job_line_per_change_and_none_for_a_repeat(api, capsys):
    submit_run(api, "r3", calls=1, per_call=3)
    assert main(["status", "r3", "--jobs", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["jobs_changed"] == 3
    jobs = api.jobs_of("acme", "s-r3-0")
    api.set_status("acme", jobs[0].job_id, "succeeded")
    assert main(["status", "r3", "--jobs", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["jobs_changed"] == 1
    lines, truncated = read(RunDir("r3").ledger)
    seen = [(x.job_id, x.status) for x in lines if x.kind == "observation"]
    assert truncated is None
    assert len(seen) == 4
    assert seen[-1] == (jobs[0].job_id, "succeeded")


def test_a_terminal_only_run_has_no_oldest_age(api, capsys):
    submit_run(api, "r4", calls=1, per_call=1)
    api.set_status("acme", api.jobs_of("acme", "s-r4-0")[0].job_id, "succeeded")
    assert main(["status", "r4", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["oldest_non_terminal_s"] is None


def test_an_unready_api_is_refused_with_4(api, capsys):
    submit_run(api, "r5")
    api.ready = False
    assert main(["status", "r5"]) == 4
    assert "refused" in capsys.readouterr().err


def test_a_missing_run_is_a_usage_error(capsys):
    assert main(["status", "nosuch"]) == 2
    assert "no ledger" in capsys.readouterr().err


def test_the_fake_still_answers_after_a_status(api):
    submit_run(api, "r6", calls=1, per_call=1)
    main(["status", "r6"])
    assert request(f"{api.dispatch_url}/readyz")[0] == 200


def test_a_call_that_made_no_batch_is_left_out_of_the_read(api, capsys):
    directory = submit_run(api, "r6", calls=2, per_call=2)
    with directory.ledger.open("a") as out:
        refused = request_line("r6", 2, 2, "s-r6-2")
        out.write(refused.model_dump_json(exclude_none=True) + "\n")
    assert main(["status", "r6", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["accepted"] == 4
