"""N.4: cancel and terminate of jobs that have not started and of jobs with a task running, for one
job and for a batch, each one run of `just failures -k <id>` that writes the record of its
catalogue entry."""

import pytest
from dsy_acceptance.failures.intake import cancel, wiring
from dsy_acceptance.failures.intake.harness import Run
from dsy_faults.bounds import bound_s

# A scenario that takes longer than its bound is flagged `over` in the record, so the waits hold
# four bounds before they give up.
PATIENCE = 4
# Jobs of a batch scenario on each side of the request.
BATCH_JOBS = 3
SINGLE_JOBS = 1
START_S = 600.0
ENDED_S = 600.0
# Above the 300 s of the repository, because the jobs of a scenario end inside it.
TIMEOUT_S = 1800


def scenario(client, scenario_id: str) -> None:
    run = Run.begin(scenario_id)
    stop = cancel.STOPS[scenario_id]
    limit = bound_s(run.entry)[0]
    with wiring.stops(client, scenario_id) as world:
        verdict = cancel.stop_jobs(
            run,
            stop,
            submit=world.submit,
            running=world.running,
            hold=wiring.admission_held,
            request=world.request(stop.action, stop.batch),
            status=world.status,
            events=world.events,
            workflows=world.world.workflows,
            stopped=world.stopped,
            quiet=lambda: wiring.queue_held() == 0,
            live=world.live,
            cap=world.cap,
            jobs=BATCH_JOBS if stop.batch else SINGLE_JOBS,
            wait_s=START_S,
            bound_s=limit,
            ended_s=ENDED_S,
            patience_s=limit * PATIENCE,
        )
    run.finish(verdict.outcome, verdict.invariants, verdict.recovered_s)
    assert verdict.outcome != "fail", run.observed


@pytest.mark.timeout(TIMEOUT_S)
def test_cancel_single(client):
    scenario(client, "cancel_single")


@pytest.mark.timeout(TIMEOUT_S)
def test_cancel_batch(client):
    scenario(client, "cancel_batch")


@pytest.mark.timeout(TIMEOUT_S)
def test_terminate_single(client):
    scenario(client, "terminate_single")


@pytest.mark.timeout(TIMEOUT_S)
def test_terminate_batch(client):
    scenario(client, "terminate_batch")
