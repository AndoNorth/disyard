"""Shared by the render tests under deploy/, which run `tilt alpha tiltfile-result`."""

import pytest


@pytest.fixture(scope="session", autouse=True)
def render_tests_run_tilt(private_tilt_runtime_dir):
    yield
