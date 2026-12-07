"""The pause of a child at one step of the code under test.

A child that gates a step runs it to its end, records that it got there, and blocks until the test
kills it. The marker file is created once, so the child the test starts again after the kill never
blocks.
"""

import os
import threading
from pathlib import Path

STEP_ENV = "CRASH_STEP"
MARK_ENV = "CRASH_MARK"


def reached(step: str) -> None:
    if os.environ.get(STEP_ENV) != step:
        return
    try:
        descriptor = os.open(os.environ[MARK_ENV], os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return
    os.close(descriptor)
    threading.Event().wait()


def append(path: str, line: str) -> None:
    with open(Path(path), "a") as out:
        out.write(line + "\n")
