"""The broker is stopped and started again, as the drill of docs/runbooks/drills/broker-down.md
does with its pod: a publish is refused while it is down, and what was queued before is delivered
after it returns, with nothing dead-lettered."""

import pytest
from dsy_broker import suite
from dsy_broker.models import BrokerUnavailable, Outcome
from dsy_broker.testing.container import _wait_ready, broker_container

pytestmark = [pytest.mark.integration, pytest.mark.isolated]

QUEUE = suite.intake_queue()
GOLDEN = suite.golden()[suite.ACCEPTED]


@pytest.fixture
def broker(t1):
    with broker_container(t1) as broker:
        yield broker


def test_publishing_waits_while_the_broker_is_down_and_resumes_when_it_is_back(broker, open_as):
    publisher = open_as("dispatch")
    assert publisher.publish(QUEUE, b"before") is Outcome.ACCEPTED

    broker.container.stop()
    with pytest.raises(BrokerUnavailable):
        publisher.publish(QUEUE, GOLDEN)
    with pytest.raises(BrokerUnavailable):
        open_as("dispatch")

    broker.container.start()
    _wait_ready(broker)
    publisher = open_as("dispatch")
    assert publisher.publish(QUEUE, GOLDEN) is Outcome.ACCEPTED

    got = open_as("admission").consumer(QUEUE).pull(2, suite.TIMEOUT_S)
    assert [d.body for d in got] == [b"before", GOLDEN]
    for delivery in got:
        delivery.ack()
    assert open_as("operator").consumer(suite.DLQ).drain(1, suite.TIMEOUT_S) == []
