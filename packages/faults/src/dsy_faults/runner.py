"""The runner behind `just failures`: selects catalogue ids, runs the test of each, closes the
batches each test submitted, marks the run on Grafana and reports the records the tests wrote.

Usage: python -m dsy_faults.runner select [-k SELECTOR ...]
       python -m dsy_faults.runner run [-k SELECTOR ...]
A selector is a catalogue id, or an id prefix ending in an underscore. Without one, every entry.
`select` prints "<id> <obs>" per entry. Exit 0 every selected scenario passed or was not reachable,
1 one failed, left no record or left a job open, 2 usage, a selector matching nothing included, and
128 plus the signal's number for a run stopped by SIGINT, SIGTERM or SIGHUP, which starts no
scenario after the one it stopped.
"""

import argparse
import contextlib
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path

import yaml

from . import batches
from .annotate import Annotator
from .bounds import REPO_ROOT
from .errors import FaultsError
from .record import path_in, read
from .report import ReportRefused, render
from .scenario import Catalogue, Entry

CATALOGUE = REPO_ROOT / "contracts/scenario/catalogue.yaml"
RUN_DIR_ENV = "DSY_FAILURES_RUN_DIR"
SCENARIO_ENV = "DSY_FAILURES_SCENARIO"
STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
# A stop reaches the whole process group, so the test has the same signal and runs its own cleanup,
# which this long a wait lets finish before the test is killed and its batches closed.
STOP_GRACE_S = 60.0
WAIT_S = 0.5


class NoMatch(FaultsError):
    def __init__(self, selectors: list[str]):
        super().__init__(f"no catalogue id matches {', '.join(map(repr, selectors))}")


def catalogue() -> list[Entry]:
    return Catalogue.model_validate(yaml.safe_load(CATALOGUE.read_text())).entries


def select(entries: list[Entry], selectors: list[str]) -> list[Entry]:
    if not selectors:
        return entries
    chosen = [
        e
        for e in entries
        if any(e.id.startswith(s) if s.endswith("_") else e.id == s for s in selectors)
    ]
    unmatched = [
        s
        for s in selectors
        if not any(e.id.startswith(s) if s.endswith("_") else e.id == s for e in entries)
    ]
    if unmatched:
        raise NoMatch(unmatched)
    return chosen


def run_dir() -> Path:
    if os.environ.get(RUN_DIR_ENV):
        return Path(os.environ[RUN_DIR_ENV])
    state = os.environ.get("DSY_STATE_DIR") or str(
        Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "disyard"
    )
    return Path(state) / "failures" / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _mark(call, what: str) -> None:
    """Grafana is a view of the run: an unreachable one is said and the run goes on."""
    try:
        call()
    except (FaultsError, OSError) as error:
        print(f"warning: grafana mark skipped, {what}: {error}", file=sys.stderr)


class Stop:
    """The first stop signal the run took, and when. Handling it only records it, so the wait on a
    test and the close of its batches carry on, and every later stop is ignored. It prints nothing,
    since a handler that writes while the interrupted code is writing raises a reentrant call."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.number: int | None = None
        self.at = 0.0
        self._clock = clock

    def __call__(self, number: int, _frame: object) -> None:
        if self.number is None:
            self.number, self.at = number, self._clock()

    @property
    def name(self) -> str:
        return signal.Signals(self.number).name if self.number is not None else ""


@contextlib.contextmanager
def stoppable(stop: Stop) -> Iterator[Stop]:
    """For the block, a stop signal is recorded on `stop`. A signal the process ignores, as under
    nohup, stays ignored, and the handlers before the block are put back after it."""
    # getsignal answers None for a handler set outside Python, which could not be put back.
    previous = {
        number: handler
        for number in STOP_SIGNALS
        if (handler := signal.getsignal(number)) not in (signal.SIG_IGN, None)
    }
    for number in previous:
        signal.signal(number, stop)
    try:
        yield stop
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


def wait_test(
    child: subprocess.Popen, stop: Stop, clock: Callable[[], float] = time.monotonic
) -> int:
    """The exit status of the test, which is killed once a stop is older than the grace."""
    while True:
        with contextlib.suppress(subprocess.TimeoutExpired):
            return child.wait(WAIT_S)
        if stop.number is not None and clock() - stop.at > STOP_GRACE_S:
            child.kill()
            return child.wait()


def close_noted(scenario_id: str, directory: Path) -> bool:
    """Closes every batch the scenario's test noted, printing what it did, and says whether none of
    their jobs is left open."""
    api = batches.Api()
    closed = batches.close(
        batches.noted(batches.notes(directory, scenario_id)), api.open_jobs, api.cancel
    )
    lines = batches.summary(scenario_id, closed)
    print(lines[0])
    for line in lines[1:]:
        print(line, file=sys.stderr)
    return not closed.left


def run_one(entry: Entry, directory: Path, annotator: Annotator, stop: Stop) -> tuple[str, bool]:
    """The verdict of one scenario, its record's or `fail` when its test left none, and whether the
    close of its batches left no job open. The close runs however the test ended."""
    if entry.obs:
        _mark(
            lambda: annotator.post(
                f"{entry.id}: start", ["run-start", f"scenario:{entry.id}"], time.time()
            ),
            "start",
        )
    directory.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        RUN_DIR_ENV: str(directory),
        SCENARIO_ENV: entry.id,
        batches.NOTES_ENV: str(batches.notes(directory, entry.id)),
    }
    child = subprocess.Popen(
        [sys.executable, "-m", "pytest", entry.test, "-m", "failure", "-q"], cwd=REPO_ROOT, env=env
    )
    try:
        returncode = wait_test(child, stop)
    finally:
        if stop.number is not None:
            print(f"stopped by {stop.name}: closing the batches of {entry.id}, then exiting")
        closed = close_noted(entry.id, directory)
    target = path_in(directory, entry.id)
    verdict = read(target).verdict if target.is_file() else "fail"
    if not target.is_file():
        print(f"no record: {entry.id} wrote none, pytest exited {returncode}", file=sys.stderr)
    if entry.obs:
        _mark(lambda: annotator.run(entry.id, verdict), "end")
    return verdict, closed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dsy_faults.runner")
    parser.add_argument("command", choices=["select", "run"])
    parser.add_argument("-k", dest="selectors", action="append", default=[])
    args = parser.parse_args(argv)
    try:
        entries = select(catalogue(), args.selectors)
    except NoMatch as error:
        print(f"usage: {error}", file=sys.stderr)
        return 2
    if args.command == "select":
        for entry in entries:
            print(entry.id, "obs" if entry.obs else "no-obs")
        return 0

    directory = run_dir()
    annotator = Annotator()
    verdicts: dict[str, str] = {}
    left_open: list[str] = []
    with stoppable(Stop()) as stop:
        for entry in entries:
            verdicts[entry.id], closed = run_one(entry, directory, annotator, stop)
            if not closed:
                left_open.append(entry.id)
            if stop.number is not None:
                break
    for scenario_id, verdict in verdicts.items():
        print(f"{verdict} {scenario_id}")
    for scenario_id in left_open:
        print(f"left open {scenario_id}", file=sys.stderr)
    records = [read(path_in(directory, i)) for i in verdicts if path_in(directory, i).is_file()]
    try:
        report = directory / "report.md"
        report.write_text(render(records))
        print(f"report: {report}")
    except ReportRefused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 128 + stop.number if stop.number is not None else 1
    if stop.number is not None:
        return 128 + stop.number
    return 1 if "fail" in verdicts.values() or left_open else 0


if __name__ == "__main__":
    sys.exit(main())
