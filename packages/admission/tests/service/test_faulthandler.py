"""A crash in a native extension leaves the Python stacks of every thread in the log of the pod."""

import os
import signal
import subprocess
import sys
import textwrap

import pytest

from .test_service import FULL

pytestmark = pytest.mark.seam

# Runs the service entrypoint with the serve loop replaced by a native crash, as the segfault of
# cproton_ffi ends the process.
CRASH = textwrap.dedent(
    """
    import os, signal
    from dsy_admission.service import __main__ as entry

    def crash(*_):
        os.kill(os.getpid(), signal.SIGSEGV)

    entry.asyncio.run = crash
    entry.setup = lambda *_, **__: None
    entry.main()
    """
)


def test_segfault_leaves_a_python_stack():
    base = {k: v for k, v in os.environ.items() if not k.startswith("DSY_")}
    done = subprocess.run(
        [sys.executable, "-c", CRASH],
        env={**base, **FULL},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == -signal.SIGSEGV, done.stderr
    assert "Fatal Python error: Segmentation fault" in done.stderr
    assert "in crash" in done.stderr
