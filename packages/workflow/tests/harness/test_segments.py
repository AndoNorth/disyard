"""A checkpointed simulate task runs as segments on the simulated clock of the pool fake: one
`run_task` activity per `segment_s`, each starting from the checkpoint the previous one uploaded,
within the job's history budget."""

import asyncio

import pytest
from dsy_workflow import testing
from dsy_workflow.models import ControlSignal
from dsy_workflow.placement import StaticPlacer
from dsy_workflow.testing import Fail, Segmented, plan

pytestmark = pytest.mark.integration

LIMIT_S = 240
HOUR_S = 3600
TASK_S = 60 * HOUR_S
MAX_HISTORY_EVENTS = 10_000
ONE = {"sim": ("simulate", [])}


class RecordingPlacer(StaticPlacer):
    """StaticPlacer that keeps the run timeout of every placement request."""

    def __init__(self):
        super().__init__()
        self.run_timeouts: list[int] = []

    def place(self, request, escalate=False):
        self.run_timeouts.append(request.run_timeout_s)
        return super().place(request, escalate)


def segmented_plan(segment_s: int, run_timeout_s: int = TASK_S):
    """A plan of one checkpointed simulate task of `run_timeout_s` run in segments."""
    base = plan(ONE, retries=1, checkpoint=frozenset({"sim"}))
    document = base.model_dump(mode="json")
    [task] = document["tasks"]
    task.update(run_timeout_s=run_timeout_s, segment_s=segment_s, checkpoint_interval_s=600)
    return type(base).model_validate(document)


async def run(
    temporal, script, job, *, max_history_events: int = MAX_HISTORY_EVENTS, placer=None, end=None
):
    """Runs `job` with `script` on the simulate pool and returns the rig, the job's result and its
    history length. A job that pauses is cancelled once `end` says its events show it."""
    client = await testing.connect(temporal)
    placer = placer or RecordingPlacer()
    build = testing.build_id()
    async with testing.rig(
        client, build_id=build, placer=placer, scripts={"simulate": script}
    ) as this:
        handle = await this.start(job, max_history_events=max_history_events)
        if end is not None:
            async with asyncio.timeout(60):
                while not end(this.control):
                    await asyncio.sleep(0.2)
            from dsy_workflow.job import JobWorkflow

            await handle.signal(JobWorkflow.cancel, ControlSignal(control_seq=1, reason=None))
        result = await handle.result()
        return this, result, (await handle.describe()).history_length


def committed(control) -> list[str]:
    return [
        e.data["checkpoint"]["uri"]
        for e in control.events.values()
        if e.type.endswith("task.checkpoint.committed.v1")
    ]


@pytest.mark.parametrize("segment_s", [HOUR_S, 6 * HOUR_S], ids=["1h", "6h"])
def test_a_60_hour_task_runs_as_segments_within_the_history_budget(temporal, segment_s, capsys):
    this, status, history = asyncio.run(
        asyncio.wait_for(
            run(temporal, lambda task: Segmented(TASK_S), segmented_plan(segment_s)), LIMIT_S
        )
    )
    calls = this.pools["simulate"].calls
    segments = TASK_S // segment_s
    assert status == "succeeded"
    assert len(calls) == segments
    assert {call.segment_s for call in calls} == {segment_s}
    assert "resume_checkpoint" not in calls[0].request.data
    starts = [call.request.data["resume_checkpoint"]["uri"] for call in calls[1:]]
    assert starts == committed(this.control)
    assert len({call.task_attempt for call in calls}) == segments
    assert history < MAX_HISTORY_EVENTS
    with capsys.disabled():
        print(
            f"\n60-hour task, {segment_s // HOUR_S}-hour segments: {segments} segments, "
            f"{history} history events"
        )


def test_segments_that_would_pass_the_history_budget_fail_the_job_by_the_history_check(temporal):
    this, status, _ = asyncio.run(
        asyncio.wait_for(
            run(
                temporal,
                lambda task: Segmented(TASK_S),
                segmented_plan(HOUR_S),
                max_history_events=200,
            ),
            LIMIT_S,
        )
    )
    assert status == "failed"
    assert len(this.pools["simulate"].calls) < TASK_S // HOUR_S
    reasons = [e.data.get("reason", "") for e in this.control.events.values()]
    assert any(reason.startswith("history-budget") for reason in reasons)


@pytest.mark.parametrize(
    ("segment_s", "run_timeout_s", "placed"),
    [(6 * HOUR_S, 600, 600), (HOUR_S, 3 * HOUR_S, HOUR_S)],
    ids=["segment-above-run", "segment-below-run"],
)
def test_a_segment_is_placed_with_its_length_and_never_more_than_the_run(
    temporal, segment_s, run_timeout_s, placed
):
    placer = RecordingPlacer()
    this, status, _ = asyncio.run(
        asyncio.wait_for(
            run(
                temporal,
                lambda task: Segmented(run_timeout_s),
                segmented_plan(segment_s, run_timeout_s),
                placer=placer,
            ),
            LIMIT_S,
        )
    )
    assert status == "succeeded"
    assert set(placer.run_timeouts) == {placed}


def test_a_segment_that_leaves_no_new_checkpoint_ends_the_task_after_one_segment(temporal):
    def ended(control) -> bool:
        return any(e.type.endswith("task.retries.exhausted.v1") for e in control.events.values())

    this, status, _ = asyncio.run(
        asyncio.wait_for(
            run(
                temporal,
                lambda task: Fail("stopped", checkpoint=False),
                segmented_plan(HOUR_S),
                end=ended,
            ),
            LIMIT_S,
        )
    )
    reasons = [
        e.data["reason"]
        for e in this.control.events.values()
        if e.type.endswith("task.retries.exhausted.v1")
    ]
    assert len(this.pools["simulate"].calls) == 1
    assert len(reasons) == 1 and "the segment left no new checkpoint" in reasons[0]
    assert status == "cancelled"


def test_segments_end_the_task_as_a_timeout_once_they_used_its_whole_run(temporal):
    run_timeout_s = 20 * HOUR_S

    def ended(control) -> bool:
        return any(e.type.endswith("task.retries.exhausted.v1") for e in control.events.values())

    placer = RecordingPlacer()
    this, status, _ = asyncio.run(
        asyncio.wait_for(
            run(
                temporal,
                lambda task: Segmented(TASK_S),
                segmented_plan(6 * HOUR_S, run_timeout_s),
                placer=placer,
                end=ended,
            ),
            LIMIT_S,
        )
    )
    calls = this.pools["simulate"].calls
    # Three whole segments and a last one of the 2 hours left of the 20.
    assert [call.segment_s for call in calls] == [6 * HOUR_S] * 3 + [2 * HOUR_S]
    assert placer.run_timeouts == [call.segment_s for call in calls]
    [reason] = [
        e.data["reason"]
        for e in this.control.events.values()
        if e.type.endswith("task.retries.exhausted.v1")
    ]
    assert reason.startswith("timeout: ")
    assert status == "cancelled"
