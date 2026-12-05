"""What the pinned wasmtime offers for a read-only directory, which decides how /resume is held."""

import subprocess

import pytest

pytestmark = pytest.mark.integration


def test_the_pinned_wasmtime_has_no_read_only_directory_option():
    """Fails when a wasmtime upgrade adds one, so /resume can then be mounted read only instead of
    re-hashed after the run."""
    help_text = subprocess.run(
        ["wasmtime", "run", "--help"], capture_output=True, text=True, check=True
    ).stdout
    assert "--dir <HOST_DIR[::GUEST_DIR]>" in help_text
    assert "readonly" not in help_text.lower().replace("-", "").replace(" ", "")
