"""A broker rendered for the soak profile recovers every intake queue and the dead-letter queue, all
full, after a restart without the memory alarm and under the high watermark of the contract.

The method is the one of the `memory` row of contracts/broker/README.md: fill, restart, and read the
peak of the container, which a restart starts afresh."""

import re
import subprocess
import threading

import pytest
from dsy_broker import suite
from dsy_broker.client import Credentials, connect
from dsy_broker.contract import topology as spec
from dsy_broker.models import Outcome
from dsy_broker.testing.container import _wait_ready, broker_container

pytestmark = [pytest.mark.integration, pytest.mark.isolated]

PEAK_FILE = "/sys/fs/cgroup/memory.peak"
STAT_FILE = "/sys/fs/cgroup/memory.stat"
MIB = 1024 * 1024
ALARM = re.compile(r"memory resource limit alarm set", re.IGNORECASE)


def fill(connection, queue: str, count: int, body: bytes) -> None:
    for _ in range(count):
        assert connection.publish(queue, body) is Outcome.ACCEPTED


class Resident:
    """The largest anonymous memory of the container while it runs, which is the resident memory of
    the broker without the page cache of the files it reads, sampled until `stop` is set."""

    def __init__(self, container):
        self.container, self.stop, self.peak = container, threading.Event(), 0
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self) -> None:
        while not self.stop.is_set():
            read = self.container.exec("cat", STAT_FILE, check=False)
            match = re.search(r"^anon (\d+)$", read.stdout, re.MULTILINE)
            if read.returncode == 0 and match:
                self.peak = max(self.peak, int(match.group(1)))

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join()


def ready(metrics: str, queues: list[str], count: int) -> dict[str, int]:
    """The ready count of each queue, once every one of them reports `count`."""
    return {
        q: suite.wait_counts(metrics, q, lambda c: c["ready"] == count)["ready"] for q in queues
    }


def dead_letter_to(connection, source: str, count: int) -> None:
    """Moves `count` messages of `source` to the dead-letter queue."""
    consumer = connection.consumer(source)
    left = count
    while left:
        for delivery in consumer.pull(min(left, 100), suite.TIMEOUT_S):
            delivery.dead_letter("ADMISSION_FAILED", "no-row: memory check")
            left -= 1


def test_soak_recovers_fifteen_full_intake_queues_and_a_full_dead_letter_queue(t1, capsys):
    max_length = spec().intake_policy.definition.max_length.value
    high_watermark = spec().memory.high_watermark_mib
    body = suite.golden()[suite.ACCEPTED]
    with broker_container(t1, "soak") as broker:
        queues = [q for q in broker.queues if q != spec().dead_letter_queue.name]
        assert len(queues) == 15
        users = {u: Credentials(u, p) for u, p in broker.passwords.items()}
        dispatch, admission = (connect(broker.address, users[u]) for u in ("dispatch", "admission"))
        try:
            fill(dispatch, queues[0], max_length, body)
            dead_letter_to(admission, queues[0], max_length)
            for queue in queues:
                fill(dispatch, queue, max_length, body)
        finally:
            dispatch.close()
            admission.close()
        dlq = spec().dead_letter_queue.name
        assert ready(broker.metrics, [*queues, dlq], max_length) == dict.fromkeys(
            [*queues, dlq], max_length
        )

        with Resident(broker.container) as resident:
            subprocess.run(
                ["docker", "restart", broker.container.id], check=True, capture_output=True
            )
            _wait_ready(broker)

        peak_mib = int(broker.container.exec("cat", PEAK_FILE).stdout) / MIB
        alarms = broker.container.exec(
            "rabbitmq-diagnostics", "-q", "alarms", check=False
        ).stdout.strip()
        logs = subprocess.run(
            ["docker", "logs", broker.container.id], capture_output=True, text=True
        )
        alarm_fired = bool(ALARM.search(logs.stdout + logs.stderr))
        with capsys.disabled():
            print(
                f"\nsoak memory: {len(queues)} intake queues at {max_length} and a full "
                f"intake.dlq, container peak {peak_mib:.1f} MiB "
                f"with page cache, resident peak {resident.peak / MIB:.1f} MiB, "
                f"high_watermark_mib {high_watermark}, "
                f"alarm fired {alarm_fired}, alarms {alarms!r}"
            )
        assert ready(broker.metrics, [*queues, dlq], max_length) == dict.fromkeys(
            [*queues, dlq], max_length
        )
        assert not alarm_fired, logs.stdout[-2000:]
        assert resident.peak / MIB < high_watermark
