"""N.2: poison on the intake path and the poison task, each one run of `just failures -k <id>` that
writes the record of its catalogue entry."""

import json

import pytest
from dsy_acceptance.e2e.intake import dead_letter_tool, parse_letters
from dsy_acceptance.failures.intake import poison, wiring
from dsy_acceptance.failures.intake.harness import Run
from dsy_broker.suite import ACCEPTED, golden
from dsy_broker.suite import poison as vectors
from dsy_faults.bounds import bound_s

# A scenario that takes longer than its bound is flagged `over` in the record, so the waits hold
# four bounds before they give up.
PATIENCE = 4
ENDED_S = 600.0
# Above the 300 s of the repository, because the jobs of a scenario end inside it.
TIMEOUT_S = 1800
TRAP = {"workload": "fault", "seed": 1, "args": {"mode": "trap"}}


def finish(run: Run, verdict) -> None:
    run.finish(verdict.outcome, verdict.invariants, verdict.recovered_s)
    assert verdict.outcome != "fail", run.observed


def intake_case(client, scenario_id: str, case: poison.Case) -> None:
    run = Run.begin(scenario_id)
    limit = bound_s(run.entry)[0] * PATIENCE
    with (
        wiring.intake(client, "n2a") as world,
        wiring.broker_address() as address,
        wiring.publisher() as publish,
        wiring.alert_reader() as alert,
    ):
        body = vectors()[case.vector][0]
        queue = wiring.intake_queue(json.loads(golden()[ACCEPTED])["priorityclass"])
        finish(
            run,
            poison.poison_intake(
                run,
                case,
                body=body,
                dlq=dead_letter_tool(address),
                publish=lambda b: publish(queue, b),
                submit=world.submit,
                status=world.status,
                workflows=world.workflows,
                alert=alert,
                bound_s=limit,
                ended_s=ENDED_S,
            ),
        )


@pytest.mark.timeout(TIMEOUT_S)
def test_poison_message(client):
    run = Run.begin("poison_message")
    with wiring.intake(client, "n2a") as world, wiring.broker_address() as address:
        dlq = dead_letter_tool(address)
        finish(
            run,
            poison.wrapped_n4(
                run,
                accepted_since=world.accepted_since,
                workflows=world.workflows,
                letters=lambda: parse_letters(dlq("list")),
            ),
        )


@pytest.mark.timeout(TIMEOUT_S)
def test_poison_previous_major(client):
    intake_case(
        client,
        "poison_previous_major",
        poison.Case(poison.PREVIOUS_MAJOR, "UNSUPPORTED_VERSION"),
    )


@pytest.mark.timeout(TIMEOUT_S)
def test_poison_schema_invalid(client):
    intake_case(client, "poison_schema_invalid", poison.Case(poison.SCHEMA_INVALID, "MALFORMED"))


@pytest.mark.timeout(TIMEOUT_S)
def test_poison_replay_terminal(client):
    run = Run.begin("poison_replay_terminal")
    limit = bound_s(run.entry)[0] * PATIENCE
    with (
        wiring.intake(client, "n2b") as world,
        wiring.broker_address() as address,
        wiring.publisher() as publish,
    ):

        def replay(job_id: str) -> bool:
            body, priority_class = world.accepted_event(job_id)
            return publish(wiring.intake_queue(priority_class), body)

        finish(
            run,
            poison.replay_terminal(
                run,
                submit=world.submit,
                status=world.status,
                workflows=world.workflows,
                events=lambda j: len(world.events(j)),
                replay=replay,
                repeats=wiring.admission_repeats,
                queue_held=wiring.queue_held,
                dlq=dead_letter_tool(address),
                bound_s=limit,
                ended_s=ENDED_S,
            ),
        )


@pytest.mark.timeout(TIMEOUT_S)
def test_poison_task(client):
    run = Run.begin("poison_task")
    with wiring.intake(client, "n2c", TRAP) as world, wiring.broker_address() as address:
        dlq = dead_letter_tool(address)
        retries = world.document["tasks"]["sim"]["retries"]
        finish(
            run,
            poison.poison_task(
                run,
                submit=lambda: world.submit(1)[0],
                status=world.report,
                events=world.events,
                workflows=world.workflows,
                letters=lambda: parse_letters(dlq("list")),
                attempts=retries + 1,
                bound_s=ENDED_S,
            ),
        )
