"""The checkpoint scenarios of the failure catalogue, each run by `just failures -k <id>` on the
running cluster under the cluster lock and ending in one record under the run folder."""

import pytest
from dsy_acceptance.failures.checkpoint import variants, wrapped

# A scenario runs a 10 minute job, waits a heartbeat timeout for every kill and repeats the work
# the kill lost, beyond the default of the suite.
TIMEOUT_S = 3600


@pytest.mark.timeout(TIMEOUT_S)
def test_ckpt_worker_kill():
    wrapped.worker_kill_hard()


@pytest.mark.timeout(TIMEOUT_S)
def test_ckpt_worker_kill_graceful():
    wrapped.worker_kill_graceful()


@pytest.mark.timeout(2 * TIMEOUT_S)
def test_ckpt_fail_at_97_patch_resume():
    wrapped.fail_at_97_patch_resume()


@pytest.mark.timeout(TIMEOUT_S)
def test_ckpt_corrupt_head_fallback():
    wrapped.corrupt_head_fallback()


@pytest.mark.timeout(TIMEOUT_S)
def test_ckpt_format_refused():
    wrapped.format_refused_scenario()


@pytest.mark.timeout(3 * TIMEOUT_S)
def test_ckpt_compressed_30d():
    wrapped.compressed_30d()


@pytest.mark.timeout(TIMEOUT_S)
def test_ckpt_engine_outage():
    variants.engine_outage()


@pytest.mark.timeout(TIMEOUT_S)
def test_ckpt_rollout():
    variants.rollout()


@pytest.mark.timeout(2 * TIMEOUT_S)
def test_ckpt_random_kills():
    variants.random_kills()


@pytest.mark.timeout(TIMEOUT_S)
def test_ckpt_pause_resume():
    variants.pause_resume()


@pytest.mark.timeout(2 * TIMEOUT_S)
def test_ckpt_state_layout_change():
    variants.state_layout_change()
