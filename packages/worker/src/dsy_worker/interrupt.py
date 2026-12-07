"""The cooperative end of a checkpointing guest: the worker creates the stop marker, the guest
writes a last checkpoint and exits, and what the marker was raised for decides the failure class
the attempt ends with. A guest that ignores the marker is killed after a bounded wait and the
checkpoint before the marker stands."""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from dsy_runtime.checkpoint_models import STOP_MARKER
from dsy_runtime.classify import Classified
from temporalio import activity

from .runner import STOP_GRACE_S, Child

# `terminationGracePeriodSeconds` of the pool pods, decision D10 of the workers spec.
GRACE_S = 75.0
# How long the SDK lets a task run on after a SIGTERM before it cancels it as a worker shutdown.
DRAIN_S = 30.0
# What one checkpoint upload and the failure's log tail upload take. An estimate.
UPLOAD_S = 20.0
# How long a guest has from the marker to its last checkpoint stored, when the task is paused or
# its segment ends. An estimate.
STOP_WAIT_S = 60.0
# The same at a shutdown: what the grace leaves after the drain, the upload and the kill.
SHUTDOWN_WAIT_S = GRACE_S - DRAIN_S - UPLOAD_S - STOP_GRACE_S

PAUSE, SHUTDOWN, SEGMENT = "pause", "shutdown", "segment"


@dataclass(frozen=True)
class Interrupted:
    """The marker was raised for `cause`, and the guest ended on it or, when `killed`, was
    stopped after the wait because it did not."""

    cause: str
    killed: bool

    def classified(self) -> Classified:
        how = "the guest ignored the stop marker" if self.killed else "final checkpoint taken"
        if self.cause == PAUSE:
            return Classified("operator_interrupt", False, f"operator_interrupt: {how}")
        if self.cause == SHUTDOWN:
            return Classified("worker_shutdown", False, f"worker_shutdown: drain: {how}")
        return Classified("stopped", False, f"stopped: the segment ended; {how}")


class Stop:
    """Raises the stop marker of one guest run, when `segment_s` of run time have passed or when
    the activity is cancelled, and waits for the guest to end on it."""

    def __init__(
        self,
        ckpt: Path,
        segment_s: float | None,
        wait_s: float = STOP_WAIT_S,
        shutdown_wait_s: float = SHUTDOWN_WAIT_S,
    ):
        self.marker = ckpt / STOP_MARKER
        self.segment_s = segment_s
        self.wait_s = wait_s
        self.shutdown_wait_s = shutdown_wait_s

    async def watch(self, reading: asyncio.Task, child: Child) -> Interrupted | None:
        """Returns when `reading` is done, None if it ended by itself. A cancel that is a pause or
        a worker shutdown is taken as a request for a final checkpoint, and any other cancel is
        raised again."""
        try:
            await asyncio.wait({reading}, timeout=self.segment_s)
        except asyncio.CancelledError:
            details = activity.cancellation_details()
            if details is None or not (details.cancel_requested or details.worker_shutdown):
                raise
            # The cancel is answered here, so it must not stay counted against the task.
            asyncio.current_task().uncancel()
            if details.worker_shutdown:
                return await self._end(reading, child, SHUTDOWN, self.shutdown_wait_s)
            return await self._end(reading, child, PAUSE, self.wait_s)
        if reading.done():
            return None
        return await self._end(reading, child, SEGMENT, self.wait_s)

    async def _end(self, reading, child: Child, cause: str, wait_s: float) -> Interrupted:
        self.marker.write_bytes(b"")
        done, _ = await asyncio.wait({reading}, timeout=wait_s)
        if done:
            return Interrupted(cause, killed=False)
        reading.cancel()
        await asyncio.wait({reading})
        await child.stop()
        return Interrupted(cause, killed=True)
