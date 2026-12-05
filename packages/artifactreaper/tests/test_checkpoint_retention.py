"""Checkpoint retention of the reaper against the windows of the contracts, with no typed number."""

from datetime import timedelta

import pytest
from dsy_artifactclient.contract import Refused, check_retention, safety_net_days
from dsy_artifactreaper.reap import load_windows

pytestmark = [pytest.mark.integration, pytest.mark.pair]

WINDOWS = load_windows()
BUCKET_EXPIRY = timedelta(days=safety_net_days()["dsy-checkpoints"])
SURPLUS = WINDOWS.checkpoint_keep + 3


def live_checkpoints(world, job):
    return [
        uri
        for (uri,) in world.db.execute(
            "SELECT uri FROM artifact WHERE producer_job = %s AND deleted_at IS NULL"
            " ORDER BY row_id",
            (job,),
        )
    ]


def test_checkpoints_of_a_running_task_are_pruned_to_the_keep_count(world, reap):
    job = world.job("running")
    references = [world.checkpoint(job, n) for n in range(SURPLUS)]

    report = reap()

    assert report.pruned_checkpoints == SURPLUS - WINDOWS.checkpoint_keep
    assert live_checkpoints(world, job) == [r.uri for r in references[-WINDOWS.checkpoint_keep :]]


def test_checkpoints_of_a_paused_job_are_kept_whatever_their_age_below_the_bucket_expiry(
    world, reap
):
    job = world.job("paused")
    references = [world.checkpoint(job, n) for n in range(SURPLUS)]

    report = reap(BUCKET_EXPIRY - timedelta(seconds=1))

    assert report.counters() == dict.fromkeys(report.counters(), 0)
    assert live_checkpoints(world, job) == [r.uri for r in references]
    assert world.deleted_rows(job) == 0


def test_checkpoints_of_a_job_stay_untrimmed_until_the_terminal_window_that_starts_at_terminal_at(
    world, reap, ago
):
    window = timedelta(days=WINDOWS.statuses["failed"].checkpoints_days)
    job = world.job("failed", ago(0))
    for n in range(SURPLUS):
        world.checkpoint(job, n)

    reap(window - timedelta(seconds=1))
    assert len(live_checkpoints(world, job)) == SURPLUS

    reap(window)
    assert live_checkpoints(world, job) == []


@pytest.mark.parametrize("status", sorted(WINDOWS.statuses))
def test_checkpoint_and_result_windows_of_a_status_are_at_most_the_bucket_expiry(status):
    net = safety_net_days()
    window = WINDOWS.statuses[status]

    assert window.checkpoints_days <= net["dsy-checkpoints"]
    assert window.results_days <= net["dsy-results"]


def test_a_checkpoint_window_above_the_bucket_expiry_is_refused():
    status = next(iter(WINDOWS.statuses))
    statuses = dict(WINDOWS.statuses)
    statuses[status] = statuses[status].model_copy(
        update={"checkpoints_days": BUCKET_EXPIRY.days + 1}
    )

    with pytest.raises(Refused, match="window-above-safety-net"):
        check_retention(WINDOWS.model_copy(update={"statuses": statuses}))
