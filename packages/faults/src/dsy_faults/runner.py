"""The runner behind `just failures`: selects catalogue ids, runs the test of each, marks the run on
Grafana and reports the records the tests wrote.

Usage: python -m dsy_faults.runner select [-k SELECTOR ...]
       python -m dsy_faults.runner run [-k SELECTOR ...]
A selector is a catalogue id, or an id prefix ending in an underscore. Without one, every entry.
`select` prints "<id> <obs>" per entry. Exit 0 every selected scenario passed or was not reachable,
1 one failed or left no record, 2 usage, a selector matching nothing included.
"""

import argparse
import os
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import yaml

from .annotate import Annotator
from .bounds import REPO_ROOT
from .errors import FaultsError
from .record import path_in, read
from .report import ReportRefused, render
from .scenario import Catalogue, Entry

CATALOGUE = REPO_ROOT / "contracts/scenario/catalogue.yaml"
RUN_DIR_ENV = "DSY_FAILURES_RUN_DIR"
SCENARIO_ENV = "DSY_FAILURES_SCENARIO"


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


def run_one(entry: Entry, directory: Path, annotator: Annotator) -> str:
    """The verdict of one scenario: its record's, or `fail` when its test left none."""
    if entry.obs:
        _mark(
            lambda: annotator.post(
                f"{entry.id}: start", ["run-start", f"scenario:{entry.id}"], time.time()
            ),
            "start",
        )
    env = {**os.environ, RUN_DIR_ENV: str(directory), SCENARIO_ENV: entry.id}
    result = subprocess.run(
        [sys.executable, "-m", "pytest", entry.test, "-m", "failure", "-q"], cwd=REPO_ROOT, env=env
    )
    target = path_in(directory, entry.id)
    verdict = read(target).verdict if target.is_file() else "fail"
    if not target.is_file():
        print(
            f"no record: {entry.id} wrote none, pytest exited {result.returncode}", file=sys.stderr
        )
    if entry.obs:
        _mark(lambda: annotator.run(entry.id, verdict), "end")
    return verdict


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
    verdicts = {e.id: run_one(e, directory, annotator) for e in entries}
    for scenario_id, verdict in verdicts.items():
        print(f"{verdict} {scenario_id}")
    records = [read(path_in(directory, i)) for i in verdicts if path_in(directory, i).is_file()]
    try:
        report = directory / "report.md"
        report.write_text(render(records))
        print(f"report: {report}")
    except ReportRefused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 1
    return 1 if "fail" in verdicts.values() else 0


if __name__ == "__main__":
    sys.exit(main())
