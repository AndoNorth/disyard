"""The intake cycle over the three priority classes of the soak profile, against RabbitMQ and
Postgres: a message of a class below queues that hold nothing is admitted in the first cycle."""

import asyncio
import json
import time

import psycopg
import pytest
from dsy_admission.intake import Intake, Work
from dsy_admission.policy import Caps, Snapshot
from dsy_broker.client import Credentials, connect
from dsy_broker.models import Outcome
from dsy_broker.tenancy import load
from dsy_broker.testing.container import broker_container
from dsy_events import to_bytes

pytestmark = [pytest.mark.integration, pytest.mark.pair]

SOAK = load("soak")
TIMEOUT_S = 10


@pytest.fixture(scope="module")
def rabbitmq(t1):
    with broker_container(t1, SOAK) as broker:
        yield broker


def ready(rabbitmq, queue: str) -> int:
    rows = json.loads(rabbitmq.ctl("list_queues", "name", "messages_ready", "--formatter", "json"))
    return next(row["messages_ready"] for row in rows if row["name"] == queue)


async def no_temporal() -> None:
    raise AssertionError("no breaker opens in this cycle")


async def nothing_else(cycle: int):
    return Snapshot(live={}, open=0), []


async def no_grant(item) -> bool:
    raise AssertionError("no resume or re-admission waits")


def test_standard_admitted_below_empty_urgent_queues(rabbitmq, admission_dsn, seed_event):
    # The soak cluster left every intake.<tenant>.standard queue unconsumed while its urgent and
    # bulk queues held nothing, so no submitted job was ever released.
    assert SOAK.priority_classes == ["urgent", "standard", "bulk"]
    event = seed_event(tenant="acme", priorityclass="standard")
    queue = "intake.acme.standard"
    dispatch = connect(rabbitmq.address, Credentials("dispatch", rabbitmq.passwords["dispatch"]))
    try:
        assert dispatch.publish(queue, to_bytes(event)) is Outcome.ACCEPTED
    finally:
        dispatch.close()
    deadline = time.monotonic() + TIMEOUT_S
    while ready(rabbitmq, queue) != 1:
        assert time.monotonic() < deadline, "the broker never showed the message ready"
        time.sleep(0.2)
    started = []

    async def start(row, accepted):
        started.append(row.job_id)
        return "started"

    intake = Intake(
        SOAK,
        Caps.of(SOAK),
        connect_broker=lambda: connect(
            rabbitmq.address, Credentials("admission", rabbitmq.passwords["admission"])
        ),
        connect_db=lambda: psycopg.connect(admission_dsn, autocommit=True),
        start=start,
        probe_temporal=no_temporal,
    )
    try:
        assert asyncio.run(intake.cycle(Work(nothing_else, no_grant))) == 0.0
    finally:
        intake.close()
    assert started == [event.jobid]
    assert intake.counts["dsy_admission_admitted_total", "standard", "short"] == 1
