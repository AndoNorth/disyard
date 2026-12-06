"""N.1: the broker restart and the admission kill between workflow start and ack, each one run of
`just failures -k <id>` that writes the record of its catalogue entry."""

import time

import pytest
from dsy_acceptance.failures.intake import broker, wiring
from dsy_acceptance.failures.intake.harness import Run
from dsy_clusterkit import CONTROL, INFRA
from dsy_faults.bounds import bound_s

# A restart that takes longer than its bound is flagged `over` in the record, so the waits hold
# four bounds before they give up.
PATIENCE = 4
ENDED_S = 600.0
# Above the 300 s of the repository, because the jobs of a scenario end inside it.
TIMEOUT_S = 1800


def finish(run: Run, verdict: broker.Verdict) -> None:
    run.finish(verdict.outcome, verdict.invariants, verdict.recovered_s)
    assert verdict.outcome != "fail", run.observed


@pytest.mark.timeout(TIMEOUT_S)
def test_broker_restart(client, cluster):
    run = Run.begin("broker_restart")
    limit = bound_s(run.entry)[0] * PATIENCE
    with wiring.intake(client, "n1a") as world:
        gone: set[str] = set()

        def in_flight(ids: list[str]) -> bool:
            return any(world.status(j) not in (*broker.TERMINAL, "accepted") for j in ids)

        def delete_broker() -> None:
            gone.update(wiring.delete(cluster, wiring.BROKER_SELECTOR))

        verdict = broker.broker_restart(
            run,
            submit=world.submit,
            in_flight=in_flight,
            delete_broker=delete_broker,
            broker_ready=lambda: wiring.replacement_ready(INFRA, wiring.BROKER_SELECTOR, gone)(),
            published=world.published,
            status=world.status,
            workflows=world.workflows,
            bound_s=limit,
            ended_s=ENDED_S,
        )
        finish(run, verdict)


@pytest.mark.timeout(TIMEOUT_S)
def test_intake_redelivery(client, cluster):
    run = Run.begin("intake_redelivery")
    limit = bound_s(run.entry)[0] * PATIENCE
    replicas = wiring.admission_replicas()
    gone: set[str] = set()

    def hold() -> None:
        wiring.scale_admission(0)
        end = time.monotonic() + limit
        while wiring.pods(CONTROL, wiring.ADMISSION_SELECTOR):
            assert time.monotonic() < end, "admission kept a pod after its scale to 0"
            time.sleep(1)

    def delete_admission() -> None:
        gone.clear()
        gone.update(wiring.delete(cluster, wiring.ADMISSION_SELECTOR))

    with wiring.intake(client, "n1b") as world:
        try:
            verdict = broker.intake_redelivery(
                run,
                hold=hold,
                submit=world.submit,
                release=lambda: wiring.scale_admission(replicas),
                started=world.started,
                drop_acks=lambda: wiring.drop_acks(cluster),
                delete_admission=delete_admission,
                admission_ready=lambda: wiring.replacement_ready(
                    CONTROL, wiring.ADMISSION_SELECTOR, gone
                )(),
                repeats=wiring.admission_repeats,
                queue_held=wiring.queue_held,
                status=world.status,
                workflows=world.workflows,
                bound_s=limit,
                ended_s=ENDED_S,
            )
        finally:
            wiring.scale_admission(replicas)
        finish(run, verdict)
