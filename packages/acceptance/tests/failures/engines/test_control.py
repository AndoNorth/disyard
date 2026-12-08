"""E.2: cancel and pause requests while Temporal is down, and the dispatch API killed during a call
of 100,000 jobs, each one run of `just failures -k <id>` that writes the record of its catalogue
entry."""

import contextlib

import pytest
from dsy_acceptance.failures.engines import control, control_live, outage
from dsy_acceptance.failures.engines.live import RESTORE_S
from dsy_acceptance.failures.intake import wiring
from dsy_acceptance.failures.intake.harness import Run
from dsy_clusterkit import CONTROL
from dsy_faults.bounds import bound_s

# Jobs of the outage scenario: one has a task running under the one simulate slot of the ci preset,
# and the others wait behind it.
JOBS = 3
START_S = 600.0
ENDED_S = 600.0
ENTRIES = 100_000
# The call is killed once a tenth of its entries are rows, so most of it is still to come.
PART = ENTRIES // 10
RESEND_PATIENCE_S = 300.0
# A scenario that takes longer than its bound is flagged `over` in the record, so the waits hold
# four bounds before they give up.
PATIENCE = 4
# Above the 300 s of the repository, because the call and the batch cancel last minutes.
TIMEOUT_S = 7200


@pytest.mark.timeout(TIMEOUT_S)
def test_control_in_outage(client):
    run = Run.begin("control_in_outage")
    limit = bound_s(run.entry)[0]
    engine = control_live.Engine()
    with control_live.outage(client) as world:
        try:
            verdict = control.control_in_outage(
                run,
                submit=world.submit,
                running=world.running,
                take_down=engine.take_down,
                unreachable=engine.unreachable,
                bring_back=engine.bring_back,
                ready=engine.ready,
                request=world.request,
                undelivered=world.undelivered,
                accepted=world.accepted,
                status=world.status,
                events=world.events,
                workflows=world.workflows,
                stopped=world.stopped,
                live=world.live,
                cap=world.cap,
                jobs=JOBS,
                wait_s=START_S,
                outage_s=outage.outage_s(run.entry, "short"),
                bound_s=limit,
                ended_s=ENDED_S,
                restore_s=RESTORE_S,
            )
        finally:
            # A run that stopped mid-outage must not leave Temporal down for the next scenario, and
            # the paused jobs are cancelled so none stays open.
            engine.bring_back()
            world.cancel_remaining(engine.ready, RESTORE_S)
    run.finish(verdict.outcome, verdict.invariants, verdict.recovered_s)
    assert verdict.outcome != "fail", run.observed


@pytest.mark.timeout(TIMEOUT_S)
def test_api_killed_100k(client, cluster):
    run = Run.begin("api_killed_100k")
    limit = bound_s(run.entry)[0]
    gone: set[str] = set()
    ready = wiring.replacement_ready(CONTROL, wiring.DISPATCH_SELECTOR, gone)

    def kill() -> None:
        gone.update(wiring.delete(cluster, wiring.DISPATCH_SELECTOR))

    # Admission is held so that the 100,000 jobs stay rows and messages, and are cancelled before
    # it comes back, so none of them starts.
    with wiring.admission_held(), control_live.killed(client) as world:
        try:
            verdict = control.api_killed(
                run,
                send=lambda: world.send(ENTRIES),
                rows=world.rows,
                published=world.published,
                kill=kill,
                ready=ready,
                resend=lambda: world.resend(RESEND_PATIENCE_S),
                entries=ENTRIES,
                part=PART,
                wait_s=START_S,
                bound_s=limit * PATIENCE,
                patience_s=limit,
            )
        finally:
            with contextlib.suppress(Exception):
                world.seen.world.client.cancel_batch(world.seen.key, "api killed")
    run.finish(verdict.outcome, verdict.invariants, verdict.recovered_s)
    assert verdict.outcome != "fail", run.observed
