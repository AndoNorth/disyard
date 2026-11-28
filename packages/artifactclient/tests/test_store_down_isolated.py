"""The object store is stopped and started again, as the drill of
docs/runbooks/drills/object-store-down.md does with its pod: a read is refused while it is down,
and the object written before is read back unchanged after it returns."""

import pytest
from dsy_artifactclient.client import ArtifactClient, RetryPolicy
from dsy_artifactclient.errors import StoreUnavailable
from dsy_events.models import ProducerRef
from dsy_itest.session import Container
from dsy_storecheck.fixtures import running, wait_until_serving
from dsy_storecheck.provision import ADMIN

pytestmark = [pytest.mark.integration, pytest.mark.isolated]

JOB = "123e4567-e89b-42d3-a456-426614174000"
LIMIT = 1_000_000
DEADLINE = 10.0
RECOVERY = 120.0


@pytest.fixture
def seaweed(t1, tmp_path):
    with running(t1, "seaweedfs", tmp_path) as started:
        started.store().create_buckets()
        yield started


def test_reading_fails_while_the_store_is_down_and_works_when_it_is_back(seaweed):
    client = ArtifactClient(
        seaweed.endpoint, seaweed.credentials["aggregate"], RetryPolicy(sleep=lambda _: None)
    )
    producer = ProducerRef(job=JOB, task="t0", attempt="r0a1")
    kept = client.put_attempt(b"survives", "result", "kept.bin", producer, "acme", "b1", 1)
    store = Container(seaweed.container_id, "seaweedfs", {})

    store.stop()
    with pytest.raises(StoreUnavailable):
        client.get_bytes(kept, LIMIT, deadline=DEADLINE)

    store.start()
    wait_until_serving(seaweed.endpoint, seaweed.credentials[ADMIN])
    assert client.get_bytes(kept, LIMIT, deadline=RECOVERY) == b"survives"
