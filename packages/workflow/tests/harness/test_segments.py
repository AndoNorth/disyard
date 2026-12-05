"""A checkpointed simulate task runs as segments on the simulated clock of the pool fake: one
`run_task` activity per `segment_s`, each starting from the checkpoint the previous one uploaded,
and the job's history grows by a fixed number of events per segment (epic 18, W.1)."""

import asyncio

import pytest
from dsy_workflow.testing import Segmented, connect

pytestmark = pytest.mark.integration

LIMIT_S = 240
HOUR_S = 3600
TASK_S = 60 * HOUR_S
MAX_HISTORY_EVENTS = 10_000
ONE = {"sim": ("simulate", [])}


def segmented_plan(plan, segment_s: int, *, run_timeout_s: int = TASK_S):
    """A plan of one checkpointed simulate task that runs `run_timeout_s` in segments."""
    base = plan(ONE, retries=1, checkpoint=frozenset({"sim"}))
    document = base.model_dump(mode="json")
    [task] = document["tasks"]
    task.update(run_timeout_s=run_timeout_s, segment_s=segment_s, checkpoint_interval_s=600)
    return type(base).model_validate(document)


async def run(temporal, rig, plan, segment_s: int, max_history_events: int = MAX_HISTORY_EVENTS):
    client = await connect(temporal)
    async with rig(client, {"simulate": lambda task: Segmented(TASK_S)}) as this:
        handle = await this.start(
            segmented_plan(plan, segment_s), max_history_events=max_history_events
        )
        status = await handle.result()
        history = (await handle.describe()).history_length
        committed = [
            e.data["checkpoint"]["uri"]
            for e in this.control.events.values()
            if e.type.endswith("task.checkpoint.committed.v1")
        ]
        return this, status, history, committed


@pytest.mark.parametrize("segment_s", [HOUR_S, 6 * HOUR_S], ids=["1h", "6h"])
def test_a_60_hour_task_runs_as_segments_within_the_history_budget(
    temporal, rig, plan, segment_s, capsys
):
    this, status, history, committed = asyncio.run(
        asyncio.wait_for(run(temporal, rig, plan, segment_s), LIMIT_S)
    )
    calls = this.pools["simulate"].calls
    segments = TASK_S // segment_s
    assert status == "succeeded"
    assert len(calls) == segments
    assert {call.segment_s for call in calls} == {segment_s}
    assert "resume_checkpoint" not in calls[0].request.data
    starts = [call.request.data["resume_checkpoint"]["uri"] for call in calls[1:]]
    assert starts == committed
    assert len({call.task_attempt for call in calls}) == segments
    assert history < MAX_HISTORY_EVENTS
    with capsys.disabled():
        print(
            f"\n60-hour task, {segment_s // HOUR_S}-hour segments: {segments} segments, "
            f"{history} history events"
        )


def test_segments_that_would_pass_the_history_budget_fail_the_job_by_the_history_check(
    temporal, rig, plan
):
    this, status, history, _ = asyncio.run(
        asyncio.wait_for(run(temporal, rig, plan, HOUR_S, max_history_events=200), LIMIT_S)
    )
    assert status == "failed"
    assert len(this.pools["simulate"].calls) < TASK_S // HOUR_S
    assert any(
        e.data.get("reason", "").startswith("history-budget")
        for e in this.control.events.values()
        if e.taskid is None
    ), "the job fails with the history-budget reason"
