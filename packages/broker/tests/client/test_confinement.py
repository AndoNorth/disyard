"""Every proton object of a connection lives and dies in that connection's container thread.

proton counts references without atomics, and a Python wrapper of a proton object calls `pn_decref`
when the last Python reference goes, in whichever thread drops it. So a delivery, link or session
wrapper that a settling or consuming thread releases races the container thread and can free a
proton object that the container thread is still using, which crashes the process in
`cproton_ffi` with no Python traceback. The tests run against a broker container: the first checks
which thread releases the wrappers, the second drives the consume, settle and reconnect pattern of
the admission cycle, with faulthandler armed, from many threads at once.
"""

import asyncio
import faulthandler
import gc
import threading
import time

import pytest
from dsy_broker import client
from dsy_broker.client import Credentials, connect
from dsy_broker.models import Outcome
from dsy_broker.testing.container import broker_container
from proton._wrapper import Wrapper

pytestmark = pytest.mark.integration

QUEUE = "intake.acme.standard"
TIMEOUT_S = 10
# Under the max length of the intake queue, so a fill never meets reject-publish.
MESSAGES = 600
CONSUMERS = 4
# Above the longest delayed retry of a message that a closed connection handed back.
SWEEP_S = 40


@pytest.fixture(scope="module")
def broker(t1):
    with broker_container(t1) as broker:
        yield broker


def open_as(broker, user: str) -> client.Connection:
    return connect(broker.address, Credentials(user, broker.passwords[user]))


def fill(broker, count: int) -> None:
    publisher = open_as(broker, "dispatch")
    try:
        for i in range(count):
            assert publisher.publish(QUEUE, b"%d" % i) is Outcome.ACCEPTED
    finally:
        publisher.close()


@pytest.fixture
def releases(monkeypatch):
    """The ids of the threads that release a proton wrapper, while the test runs."""
    seen: list[int] = []
    release = Wrapper.__del__

    def recording(self):
        seen.append(threading.get_ident())
        release(self)

    monkeypatch.setattr(Wrapper, "__del__", recording)
    return seen


def test_settled_deliveries_are_released_in_the_container_thread(broker, releases):
    fill(broker, 100)
    consumer_connection = open_as(broker, "admission")
    consumer = consumer_connection.consumer(QUEUE)
    # Wrappers that other tests left as garbage are released here, and are not this connection's.
    gc.collect()
    releases.clear()
    for _ in range(100):
        (delivery,) = consumer.drain(1, TIMEOUT_S)
        delivery.ack()
        del delivery
        gc.collect()
    outside = [ident for ident in releases if ident != consumer_connection._thread.ident]
    consumer_connection.close()
    assert releases, "no proton wrapper was released, so the check saw nothing"
    assert not outside, f"{len(outside)} of {len(releases)} wrappers were released outside it"


def test_consume_settle_and_reconnect_from_many_threads(broker):
    faulthandler.enable()
    fill(broker, MESSAGES)
    acked: list[bytes] = []
    lock = threading.Lock()
    stop = threading.Event()

    async def consume(index: int) -> None:
        connection = await asyncio.to_thread(open_as, broker, "admission")
        consumer = await asyncio.to_thread(connection.consumer, QUEUE)
        settled = 0
        while not stop.is_set():
            got = await asyncio.to_thread(consumer.drain, 1, TIMEOUT_S)
            if not got:
                return await asyncio.to_thread(connection.close)
            delivery = got[0]
            await asyncio.to_thread(delivery.ack)
            with lock:
                acked.append(delivery.body)
            del delivery, got
            settled += 1
            if settled % 25 == 0:
                await asyncio.to_thread(connection.close)
                connection = await asyncio.to_thread(open_as, broker, "admission")
                consumer = await asyncio.to_thread(connection.consumer, QUEUE)

    async def collect() -> None:
        while not stop.is_set():
            gc.collect()
            await asyncio.sleep(0.01)

    async def run() -> None:
        collecting = asyncio.create_task(collect())
        await asyncio.gather(*(consume(i) for i in range(CONSUMERS)))
        stop.set()
        await collecting

    asyncio.run(run())
    # A connection closed right after an ack may not have sent it, and the message then comes back
    # after its delayed retry, so a last pass collects what is left.
    wanted = {b"%d" % i for i in range(MESSAGES)}
    sweeper = open_as(broker, "admission")
    consumer = sweeper.consumer(QUEUE)
    deadline = time.monotonic() + SWEEP_S
    while wanted - set(acked) and time.monotonic() < deadline:
        for delivery in consumer.drain(100, TIMEOUT_S):
            delivery.ack()
            acked.append(delivery.body)
    sweeper.close()
    assert wanted <= set(acked)
