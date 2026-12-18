"""A checkpoint scenario that fails, runs out of time or is stopped from outside cancels the jobs
it submitted, so none goes on holding a simulate slot for the next run. Runs without a cluster."""

import contextlib
import importlib.util
import signal
import uuid
from pathlib import Path

import pytest
from dsy_acceptance.checkpoint.select import SCENARIOS
from dsy_acceptance.clients import api
from dsy_acceptance.failures.execution import surfaces

ROOT = Path(__file__).resolve().parents[4]


@pytest.fixture
def cancelled(monkeypatch) -> list[str]:
    """The batch keys live() cancelled, with stand-ins for the forwards and clients it opens."""
    keys: list[str] = []

    async def connect(address):
        return None

    async def make_current(client, context):
        return None

    monkeypatch.setattr(surfaces, "forwarded", lambda *_: contextlib.nullcontext("127.0.0.1:1"))
    monkeypatch.setattr(surfaces.postgres, "connect", lambda _: contextlib.nullcontext(None))
    monkeypatch.setattr(surfaces.temporal, "connect", connect)
    monkeypatch.setattr(surfaces, "make_deployed_current", make_current)
    monkeypatch.setattr(api.Api, "cancel_batch", lambda self, key, reason: keys.append(key))
    return keys


def stop_with(number: signal.Signals):
    def end() -> None:
        signal.raise_signal(number)

    return end


def fail() -> None:
    raise RuntimeError("the scenario failed")


@pytest.mark.parametrize(
    ("end", "raised", "message"),
    [
        (stop_with(signal.SIGTERM), KeyboardInterrupt, "stopped by SIGTERM"),
        (stop_with(signal.SIGHUP), KeyboardInterrupt, "stopped by SIGHUP"),
        (fail, RuntimeError, "the scenario failed"),
    ],
    ids=["SIGTERM", "SIGHUP", "error"],
)
def test_a_run_that_ends_early_cancels_the_batch_of_every_job_it_submitted(
    cancelled, end, raised, message
):
    # A stop live() misses is recorded here instead of ending the test process.
    missed: list[int] = []

    def record(number, _frame):
        missed.append(number)

    before = {stop: signal.signal(stop, record) for stop in (signal.SIGTERM, signal.SIGHUP)}
    try:
        batches = [api.batch_key("ckpt"), api.batch_key("ckpt")]
        with pytest.raises(raised, match=message), surfaces.live() as live:
            live.jobs.extend(surfaces.Job(str(uuid.uuid4()), b, None, "e2e") for b in batches)
            end()
        assert cancelled == batches
        assert missed == []
        assert all(signal.getsignal(stop) is record for stop in before)
    finally:
        for stop, handler in before.items():
            signal.signal(stop, handler)


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_a_scenario_that_runs_out_of_time_fails_inside_its_test(scenario):
    """pytest-timeout's signal method raises in the test, so the live block cancels the scenario's
    job; its thread method would end the process at once with the job still running."""
    path, name = SCENARIOS[scenario].split("::")
    spec = importlib.util.spec_from_file_location(f"scenario_{scenario}", ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    marks = [m for m in getattr(module, name).pytestmark if m.name == "timeout"]
    assert [m.kwargs.get("method") for m in marks] == ["signal"]
