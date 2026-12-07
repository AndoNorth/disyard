"""The stop marker (issue K.4 of the checkpoint epic): a pause cancel ends the attempt as
operator_interrupt with the guest's last checkpoint, a guest that ignores the marker is killed
after the bound with the previous checkpoint kept, and the marker ends a segment after segment_s."""

import asyncio
import json
import sys
import time
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import fake_guest  # noqa: E402
from dsy_artifactclient.checkpoint import verify_checkpoint  # noqa: E402
from dsy_artifactclient.client import ArtifactClient  # noqa: E402
from dsy_events.models import ProducerRef  # noqa: E402
from dsy_runtime.checkpoint_parser import LineParser  # noqa: E402
from dsy_worker import activity  # noqa: E402
from dsy_worker.checkpointing import Uploader  # noqa: E402
from dsy_worker.interrupt import SEGMENT, Interrupted, Stop  # noqa: E402
from dsy_worker.pools import Context, simulate  # noqa: E402
from dsy_worker.resume import restore  # noqa: E402
from dsy_workflow.contract import check_failure  # noqa: E402
from dsy_workflow.models import RaisedFailure, TaskInput  # noqa: E402
from dsy_workflow.testing import connect  # noqa: E402
from dsy_workflow.testing.pool import run_task_once  # noqa: E402
from temporalio.worker import Worker  # noqa: E402

pytestmark = pytest.mark.integration

VECTOR = Path(__file__).resolve().parents[3] / "contracts/activity/vectors/task-input/valid"
# The unit of work of the fake guest between two polls of the marker. It rewrites one file name
# for every checkpoint, so a step slower than an upload keeps a line from naming a replaced file.
STEP_S = 0.3
# A guest that stored one checkpoint and then never looks at the marker again.
IGNORES = """
import sys, time
from pathlib import Path
from dsy_runtime.testing.checkpointing_guest import checkpoint
Path(sys.argv[2]).write_text(str(__import__("os").getpid()))
print(checkpoint(Path(sys.argv[1]), 10, 3, 1), file=sys.stderr, flush=True)
time.sleep(300)
"""


@pytest.fixture(scope="module")
def store(pool_store, tmp_path_factory):
    client = ArtifactClient(pool_store.endpoint, pool_store.credentials["simulate"])
    asyncio.run(fake_guest.warm(client, tmp_path_factory.mktemp("warm")))
    return client


def new_task() -> TaskInput:
    task = TaskInput.model_validate_json((VECTOR / "simulate-checkpointed.json").read_text())
    return task.model_copy(update={"batch_id": str(uuid.uuid4())})


def run_pause(address, store, state, given, interrupt=True):
    """The pause cancel of one `run_task` served on a queue of its own, and what it came back
    with together with the heartbeats seen up to the cancel."""
    state.mkdir()
    context = Context(store=store, scratch=state / "scratch", slot_memory_mib=384)

    async def body():
        client = await connect(address)
        queue = f"dsy-simulate-{uuid.uuid4()}"
        patched = activity.path_of
        activity.path_of = lambda event: given
        try:
            with activity.serving(context, state / "tmp"):
                async with Worker(
                    client, task_queue=queue, activities=[activity.run_task],
                    max_concurrent_activities=1,
                ):  # fmt: skip
                    seen = []
                    outcome = await run_task_once(
                        client, queue, new_task(), interrupt=interrupt, seen=seen
                    )
                    return outcome, seen
        finally:
            activity.path_of = patched

    outcome, seen = asyncio.run(asyncio.wait_for(body(), 180))
    failure = RaisedFailure.model_validate(
        {"type": outcome["type"], "details": outcome["details"][0]}
    )
    check_failure(failure)
    return failure, seen


@pytest.mark.pair
def test_a_pause_cancel_ends_as_operator_interrupt_with_the_last_checkpoint_of_the_guest(
    temporal, store, tmp_path
):
    state = tmp_path / "state"
    given = fake_guest.path(state, store, fake_guest.guest_argv(4, 100_000, STEP_S))
    failure, seen = run_pause(temporal, store, state, given)
    assert failure.type == "operator_interrupt"
    assert json.loads((state / fake_guest.ENDED).read_text())["killed"] is False
    last = fake_guest.stored_lines(state)[-1]
    final = failure.details.checkpoint
    assert verify_checkpoint(store, final).progress == last["progress"]
    # The guest wrote one more checkpoint on the marker than the heartbeat that led to the cancel.
    at_cancel = seen[-1].checkpoint
    assert int(final.uri.split("/")[-2]) > int(at_cancel.uri.split("/")[-2])


@pytest.mark.pair
def test_a_guest_that_ignores_the_marker_is_killed_after_the_bound_and_the_last_checkpoint_stands(
    temporal, store, tmp_path
):
    state = tmp_path / "state"
    pid_file = state / "pid"

    def argv(ckpt):
        return [sys.executable, "-u", "-c", IGNORES, str(ckpt), str(pid_file)]

    given = fake_guest.path(state, store, argv, wait_s=3)
    started = time.monotonic()
    failure, _ = run_pause(temporal, store, tmp_path / "run", given)
    assert failure.type == "operator_interrupt"
    assert time.monotonic() - started < 60
    ended = json.loads((state / fake_guest.ENDED).read_text())
    assert ended["killed"] is True
    [only] = fake_guest.stored_lines(state)
    assert verify_checkpoint(store, failure.details.checkpoint).progress == only["progress"]
    assert failure.details.checkpoint.uri.split("/")[-2] == "1"
    assert not Path(f"/proc/{pid_file.read_text()}").exists()


def producer(attempt: str) -> ProducerRef:
    return ProducerRef(job="3f2b8c1e-5a7d-4e90-8b6a-1c2d3e4f5a6b", task="sim-0", attempt=attempt)


def test_a_segment_of_two_seconds_ends_on_the_marker_and_a_second_attempt_ends_the_task(
    tmp_path, store
):
    batch = str(uuid.uuid4())
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()

    def attempt(directory, attempt_id, argv, stop, resume=None):
        context = Context(store=store, scratch=directory, slot_memory_mib=384)
        up = Uploader(store, directory, producer(attempt_id), "acme", batch, 0, "cd" * 32, None)
        began = time.monotonic()
        result = asyncio.run(simulate._run(argv, directory, context, LineParser(), up, stop))
        return result, context, time.monotonic() - began

    guest = fake_guest.guest_argv(4, 100_000, STEP_S)
    (exit, _, ended), context, took = attempt(first, "r0a1", guest(first), Stop(first, 2))
    assert (exit.code, ended) == (0, Interrupted(SEGMENT, killed=False))
    assert ended.classified().cls == "stopped"
    assert 2 <= took < 10
    steps = json.loads((first / "checkpoint.bin").read_bytes())["step"]
    assert verify_checkpoint(store, context.checkpoint).progress == steps / 100_000

    resume = second / "resume"
    restore(store, context.checkpoint, resume, None)
    again = [*fake_guest.guest_argv(5, steps + 3, 0.01)(second), "--resume", str(resume)]
    (exit, _, ended), context, _ = attempt(second, "r0a2", again, Stop(second, 60))
    assert (exit.code, ended) == (0, None)
    assert json.loads((second / "checkpoint.bin").read_bytes())["step"] == steps + 3
    assert verify_checkpoint(store, context.checkpoint).progress == 1
