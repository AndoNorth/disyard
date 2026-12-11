"""C1: a paced job is paused and resumed through the control API and ends from its checkpoint.

Direct reads, each a row of the Direct reads table of docs/acceptance-ladder.md: the job's events
(Postgres, read-only), the activity requests of its workflow history and its pending activity
(Temporal) and the objects of its checkpoints, read as the simulate role, the only one that
reads the checkpoint bucket.
"""

import asyncio
import contextlib
import json
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from dsy_acceptance.clients import api, postgres, store, temporal
from dsy_acceptance.e2e import control
from dsy_acceptance.smoke import forwarded
from dsy_clusterkit import INFRA


@pytest.fixture(scope="module")
def reads() -> Iterator[SimpleNamespace]:
    """The checkpoint objects, the event rows and the activity requests of a job, behind forwards
    held for the module."""
    loop = asyncio.new_event_loop()
    with contextlib.ExitStack() as stack:
        database = stack.enter_context(forwarded(INFRA, "pod/appdb-0", 5432))
        objects = stack.enter_context(forwarded(INFRA, "svc/objectstore", 8333))
        server = stack.enter_context(forwarded(INFRA, "svc/temporal-frontend", 7233))
        conn = stack.enter_context(postgres.connect(database))
        workflows = loop.run_until_complete(temporal.connect(server))
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))

        def requests(job_id: str) -> list[dict]:
            found = []
            for event in loop.run_until_complete(temporal.history(workflows, job_id)):
                scheduled = event.activity_task_scheduled_event_attributes
                if scheduled.activity_type.name == "run_task":
                    found.append(json.loads(scheduled.input.payloads[0].data))
            return found

        def activity_started(job_id: str) -> datetime | None:
            """When the pending run_task activity of the job last started, None while none is."""

            async def describe():
                return await temporal.describe(await temporal.connect(server), job_id)

            # The polling that calls this runs inside an event loop, so the read gets a thread.
            described = pool.submit(asyncio.run, describe()).result()
            for pending in described.raw_description.pending_activities:
                if pending.activity_type.name == "run_task" and pending.HasField(
                    "last_started_time"
                ):
                    return pending.last_started_time.ToDatetime(tzinfo=UTC)
            return None

        yield SimpleNamespace(
            fetch=lambda uri, role: store.fetch(uri, role, f"http://{objects}"),
            events=lambda job_id: postgres.events(conn, job_id),
            requests=requests,
            activity_started=activity_started,
        )
    loop.close()


TOTAL_S = control.PACED["args"]["sim_seconds"]


@pytest.mark.scenario("C1")
def test_c1_a_paused_job_resumes_from_its_checkpoint(client: api.Api, batches, reads):
    """C1: a 35 s `paced_sim` job pauses with a checkpoint row, releases its slot, and after the
    resume starts from that checkpoint and ends `succeeded` with the straight run's result.

    Lower level proof: the fake checkpointing guest and `paced_sim` conformance of
    `packages/runtime/tests`, and the workflow's pause tests with fake checkpoint references.
    """
    source = client.upload_source(control.paced_bundle("c1"))
    trail = control.pause_resume(
        client,
        control.control_call(client),
        control.paced_document(source),
        batches(),
        guest_running=control.guest_running_for(reads),
    )
    kept = control.stored_before_pause(trail, reads, TOTAL_S)
    control.check_restore(trail, reads, kept, TOTAL_S)


@pytest.mark.scenario("C1")
def test_c1_a_patched_bundle_resumes_from_its_checkpoint(client: api.Api, batches, reads):
    """C1 with a patch: the job resumes with a source bundle whose workload code changed and whose
    checkpoint format did not, which compiles again and restores the checkpoint the pause stored.

    A new source each run, so the compile is a cache miss and not a hit from an earlier run.
    """
    source = client.upload_source(control.paced_bundle("c1"))
    patched = client.upload_source(control.paced_bundle("c1", uuid.uuid4().hex))
    trail = control.pause_resume(
        client,
        control.control_call(client),
        control.paced_document(source),
        batches(),
        patch=control.paced_document(patched),
        guest_running=control.guest_running_for(reads),
    )
    kept = control.stored_before_pause(trail, reads, TOTAL_S)
    control.check_restore(trail, reads, kept, TOTAL_S)
    control.check_recompiled(trail, reads)
