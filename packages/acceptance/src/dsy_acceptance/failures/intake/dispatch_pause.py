"""The dispatch API with one step of its first submit chunk held, for the crash windows that a
force delete cannot hit in the few milliseconds they last.

A ConfigMap carries this file into the dispatch pod, which runs it in place of the image's
entrypoint with CRASH_WINDOW_STEP naming the step (`rows` or `publish`). It wraps the step, with the
real store and gateway, and then runs `python -m dsy_dispatchapi.service` unchanged. A thread held
by the step waits on an event nobody sets, so the pod's probes and its other threads run on and the
scenario's force delete is what ends the hold.

Only the first chunk of a call whose rows are new holds. A call sent again to the replacement pod
finds its first chunk's rows already stored, so it is never held, and the reconciler's publishes
never are, because only the thread that inserted the first chunk is marked to hold.

The file runs inside the image, so it imports nothing of this package.
"""

import os
import runpy
import sys
import threading
from collections.abc import Callable

STEP_ENV = "CRASH_WINDOW_STEP"
STEPS = ("rows", "publish")


def line(step: str) -> str:
    """What the pod logs once the step is held, which the scenario reads as the held state."""
    return f"crash-window-pause step={step} held"


def _forever() -> None:
    threading.Event().wait()


def install(
    step: str,
    hold: Callable[[], None] = _forever,
    say: Callable[[str], None] = lambda text: print(text, file=sys.stderr, flush=True),
) -> None:
    from dsy_dispatchapi import publish, submit

    if step not in STEPS:
        raise ValueError(f"{STEP_ENV}={step!r} is not one of {', '.join(STEPS)}")
    marked = threading.local()
    insert = submit._Call._insert
    receipt = publish.Publisher._receipt

    def held() -> None:
        say(line(step))
        hold()

    def inserted(self, jobs):
        first = not getattr(self, "_pause_seen_chunk", False)
        self._pause_seen_chunk = True
        marked.publishing = False
        answers = insert(self, jobs)
        if first and self.accepted:
            if step == "rows":
                held()
            else:
                marked.publishing = True
        return answers

    def received(self, conn, event):
        if getattr(marked, "publishing", False):
            marked.publishing = False
            held()
        receipt(self, conn, event)

    submit._Call._insert = inserted
    if step == "publish":
        publish.Publisher._receipt = received


def main() -> None:
    install(os.environ[STEP_ENV])
    sys.argv = ["dsy_dispatchapi.service"]
    runpy.run_module("dsy_dispatchapi.service", run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
