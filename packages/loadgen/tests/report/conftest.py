"""A fake API, a state directory and a ledger builder for the report tests."""

import json
from datetime import UTC, datetime

import pytest
from dsy_loadgen.http import stream
from dsy_loadgen.ledger import RunDir
from dsy_loadgen.models import CallLine, EntryLine, RequestLine, RunLine
from dsy_loadgen.testing import FakeApi

TS = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)
SHA = "a" * 64
TEMPLATE = {"schema": "urn:dsy:schema:job:1.0", "tasks": {}}
SCENARIO = {
    "schema": "urn:dsy:schema:load:1.0",
    "name": "s",
    "seed": 7,
    "tenants": [{"name": "acme", "shape": "sim"}],
    "shapes": [{"name": "sim", "aggregate": "digest_list"}],
    "arrival": {"kind": "burst"},
    "jobs": 1,
}


@pytest.fixture
def api():
    with FakeApi() as fake:
        yield fake


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path))


def write(directory: RunDir, lines: list) -> None:
    with directory.ledger.open("w") as out:
        for line in lines:
            out.write(line.model_dump_json(exclude_none=True) + "\n")


def run_line(run_id: str, endpoint: str, scenario: dict | None = None, directory=None) -> RunLine:
    sha = directory.write_scenario(scenario) if scenario else SHA
    return RunLine(
        kind="run", ts=TS, run_id=run_id, scenario="s", scenario_sha256=sha, templates=[SHA],
        seed=7, api_contract=3, endpoint=endpoint, started=TS,
    )  # fmt: skip


def request_line(run_id, n, per_call, key, tenant="acme") -> RequestLine:
    return RequestLine(
        kind="request", ts=TS, run_id=run_id, call_id=f"c{n}", group="g", call_index=n,
        batch_key=key, tenant=tenant, entries=per_call, first_index=0, last_index=per_call - 1,
        job_base=n * per_call, template_sha256=SHA, priority_class="standard", job_class="short",
        planned_at=0, sent_at=0,
    )  # fmt: skip


@pytest.fixture
def submit(api):
    """Submits `calls` batches to the fake and writes the ledger a client would have. With
    `cut`, the ledger ends after the request lines, as a crashed run's does."""

    def submit_run(run_id, calls=1, per_call=3, scenario=None, cut=False) -> RunDir:
        directory = RunDir(run_id).create()
        lines = [run_line(run_id, api.dispatch_endpoint, scenario, directory)]
        for n in range(calls):
            key = f"s-{run_id}-{n}"
            body = [json.dumps({"batch_key": key, "template": TEMPLATE}).encode() + b"\n"]
            body += [
                json.dumps({"index": i, "seed": i, "parameters": {}}).encode() + b"\n"
                for i in range(per_call)
            ]
            answers = stream(f"{api.dispatch_url}/v1/tenants/acme/batches", body)
            lines.append(request_line(run_id, n, per_call, key))
            if cut:
                continue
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
        write(directory, lines)
        return directory

    return submit_run
