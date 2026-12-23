"""A load step of a point against the fake API: the times it reads for each job."""

from datetime import UTC, datetime

import pytest
from dsy_characterize.points.live import StepFailed, dsy_load_step, read_step
from dsy_loadgen.ledger import RunDir
from dsy_loadgen.models import EntryLine, ObservationLine, Scenario
from dsy_loadgen.testing import FakeApi

# Two idle level 0 jobs as the live API answered them: created_at, terminal_at.
READINGS = [
    (
        datetime(2026, 12, 12, 15, 5, 47, 595724, tzinfo=UTC),
        datetime(2026, 12, 12, 15, 5, 52, 318184, tzinfo=UTC),
    ),
    (
        datetime(2026, 12, 12, 15, 5, 57, 594401, tzinfo=UTC),
        datetime(2026, 12, 12, 15, 6, 3, 308043, tzinfo=UTC),
    ),
]
SCENARIO = Scenario.model_validate(
    {
        "schema": "urn:dsy:schema:load:1.0",
        "name": "characterize-latency",
        "seed": 16,
        "tenants": [{"name": "acme", "shape": "echo"}],
        "shapes": [{"name": "echo", "aggregate": "digest_list"}],
        "arrival": {"kind": "burst"},
        "jobs": 2,
        # Off, so the step reaches for no cluster's Prometheus or Grafana.
        "observers": {"prometheus": {"mode": "off"}, "grafana": {"mode": "off"}},
    }
)


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path / "state"))


def test_a_step_times_each_job_from_its_own_created_at_to_its_own_terminal_at(
    tmp_path, monkeypatch
):
    """Every job of a step ended well before the reconcile's poll saw it, and the step reads the
    job's own end, not the poll's time."""
    readings = iter(READINGS)
    with FakeApi() as api:
        insert = api._insert

        def ended_at_once(*args, **kwargs):
            job = insert(*args, **kwargs)
            job.move("succeeded")
            job.created_at, job.terminal_at = next(readings)
            return job

        monkeypatch.setattr(api, "_insert", ended_at_once)
        step = dsy_load_step(tmp_path, api.dispatch_endpoint, api.control_endpoint)
        run = step(SCENARIO, "lat-idle")
    assert sorted(run.end_to_end_s) == pytest.approx([4.72246, 5.713642])
    assert run.terminal_at == [end.timestamp() for _, end in READINGS]
    assert run.succeeded == 2


def test_a_step_whose_ended_job_carries_no_times_fails_and_never_uses_the_poll_time():
    directory = RunDir("lat-old").create()
    job_id = "9cf8765e-c7f3-5c08-a826-4ba570a4827b"
    created, _ = READINGS[0]
    lines = [
        EntryLine(
            kind="entry", ts=created, run_id="lat-old", call_id="0", batch_key="b-0", index=0,
            key="b-0/0", job_id=job_id, outcome="accepted",
        ),
        ObservationLine(
            kind="observation", ts=datetime(2026, 12, 12, 15, 8, 7, 757243, tzinfo=UTC),
            run_id="lat-old", name="job", tenant="acme", batch_key="b-0", job_id=job_id,
            status="succeeded",
        ),
    ]  # fmt: skip
    directory.ledger.write_text("".join(x.model_dump_json(exclude_none=True) + "\n" for x in lines))
    with pytest.raises(StepFailed, match=job_id):
        read_step("lat-old", 1)
