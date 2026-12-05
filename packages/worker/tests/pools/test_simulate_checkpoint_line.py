"""A malformed CHECKPOINT line on a checkpointing guest's stderr ends the run at once."""

import asyncio
import sys
import time

from dsy_runtime.checkpoint_parser import LineParser
from dsy_worker.pools import simulate

GOOD = (
    'CHECKPOINT {"format_version":1,"path":"c.bin","progress":0.5,"sequence":1,'
    '"sha256":"' + "ab" * 32 + '"}'
)


def run(script: str, tmp_path, parser):
    argv = [sys.executable, "-u", "-c", script]
    return asyncio.run(simulate._run(argv, tmp_path, None, parser))


def test_a_malformed_line_stops_a_guest_that_would_run_on(tmp_path):
    script = f"import time; print({GOOD!r}); print('CHECKPOINT not json'); time.sleep(60)"
    started = time.monotonic()
    _, tail, malformed = run(script, tmp_path, LineParser())
    assert time.monotonic() - started < 30
    assert malformed.classified().cls == "checkpoint_line_malformed"
    assert malformed.reason.startswith("bad-line:")
    assert b"CHECKPOINT not json" in tail


def test_the_same_output_without_a_parser_is_never_rejected(tmp_path):
    exit, _, malformed = run("print('CHECKPOINT not json')", tmp_path, None)
    assert (exit.code, malformed) == (0, None)
