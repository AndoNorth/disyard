"""A fake API, a state directory and a ledger builder for the control tests."""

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


def make_scenario(controls=()) -> dict:
    return {
        "schema": "urn:dsy:schema:load:1.0",
        "name": "s",
        "seed": 7,
        "tenants": [
            {"name": "acme", "shape": "sim"},
            {"name": "e2e", "shape": "bad"},
        ],
        "shapes": [
            {"name": "sim", "aggregate": "digest_list"},
            {"name": "bad", "aggregate": "digest_list", "bundle": {"fault": 0.5}},
        ],
        "arrival": {"kind": "burst"},
        "jobs": 1,
        "controls": list(controls),
        # Off, so a control reaches for no cluster's Prometheus or Grafana.
        "observers": {"prometheus": {"mode": "off"}, "grafana": {"mode": "off"}},
    }


@pytest.fixture
def scenario():
    return make_scenario


@pytest.fixture
def api():
    with FakeApi() as fake:
        yield fake


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path))


@pytest.fixture
def submit(api):
    """Submits one call per tenant of `tenants` to the fake, `per_call` jobs each, and writes the
    ledger a client would have; the job number runs on across the calls."""

    def submit_run(run_id, tenants=("acme",), per_call=3, doc=None, group="g") -> RunDir:
        directory = RunDir(run_id).create()
        doc = doc or make_scenario()
        lines = [
            RunLine(
                kind="run", ts=TS, run_id=run_id, scenario="s",
                scenario_sha256=directory.write_scenario(doc), templates=[SHA], seed=7,
                api_contract=3, endpoint=api.dispatch_endpoint, started=TS,
            )
        ]  # fmt: skip
        for n, tenant in enumerate(tenants):
            key = f"s-{run_id}-{n}"
            body = [json.dumps({"batch_key": key, "template": TEMPLATE}).encode() + b"\n"]
            body += [
                json.dumps({"index": i, "seed": i, "parameters": {}}).encode() + b"\n"
                for i in range(per_call)
            ]
            answers = stream(f"{api.dispatch_url}/v1/tenants/{tenant}/batches", body)
            lines.append(
                RequestLine(
                    kind="request", ts=TS, run_id=run_id, call_id=f"c{n}", group=group,
                    call_index=n, batch_key=key, tenant=tenant, entries=per_call,
                    first_index=0, last_index=per_call - 1, job_base=n * per_call,
                    template_sha256=SHA, priority_class="standard", job_class="short",
                    planned_at=0, sent_at=0,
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

    return submit_run
