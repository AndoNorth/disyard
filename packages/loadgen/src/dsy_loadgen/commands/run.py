"""Submit a scenario to the dispatch API and write its ledger.

SIGTERM stops a run: it sends no new call, and it exits once every call it sent is answered and
written to the ledger, so a run stopped this way leaves no call cut."""

import argparse
import secrets
import signal
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from ..arrival import Backlog
from ..client import Changed, ClientError, Sources, check_ready, execute
from ..control import ControlError
from ..http import HttpError
from ..ledger import LedgerError, RunDir
from ..models import BATCH_KEY_MAX, Scenario
from ..observe import RunObserver
from ..runner import Stop
from ..scenario import parse, read
from ..validate import check

STUB = False
LANE = "C"
OK, CHECK_FAILED, USAGE, REFUSED = 0, 1, 2, 4
DISPATCH_ENDPOINT = "127.0.0.1:18081"
CONTROL_ENDPOINT = "127.0.0.1:18080"
# The batch key is `<scenario>-<run id>-<call index>`, and the call index has at most 6 digits.
SHOWN = 20
RUN_ID_ROOM = BATCH_KEY_MAX - 60 - 2 - 6


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("file", nargs="?", type=Path, help="a YAML or JSON scenario")
    parser.add_argument("--run-id", help="the run's name, default the UTC time and 6 hex digits")
    parser.add_argument("--resume", metavar="RUN", help="finish the run of this id")
    parser.add_argument("--endpoint", default=DISPATCH_ENDPOINT, help="host:port of dispatch")
    parser.add_argument("--control-endpoint", default=CONTROL_ENDPOINT, help="host:port of control")
    parser.add_argument(
        "--allow-backlog", action="store_true", help="hold-depth: start above a depth of 0"
    )


def new_run_id() -> str:
    return f"{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{secrets.token_hex(3)}"


def run(args: argparse.Namespace, sources: Sources | None = None) -> int:
    """`sources` builds the bundles of the run, the workload library's by default."""
    if args.resume and args.run_id:
        print("usage: --resume takes a run id, and no --run-id", file=sys.stderr)
        return USAGE
    run_id = args.resume or args.run_id or new_run_id()
    if len(run_id) > RUN_ID_ROOM or "/" in run_id:
        print(f"usage: {run_id!r} is not a usable run id", file=sys.stderr)
        return USAGE
    directory = RunDir(run_id)
    scenario = _scenario(args, directory)
    if isinstance(scenario, int):
        return scenario
    if not args.resume and directory.ledger.exists():
        print(f"usage: run {run_id} exists, resume it with --resume {run_id}", file=sys.stderr)
        return USAGE
    try:
        check_ready(args.endpoint)
    except HttpError as error:
        print(f"refused: {error}", file=sys.stderr)
        return REFUSED
    try:
        with stopped_by_sigterm() as stop:
            result = execute(
                scenario, run_id, args.endpoint, directory,
                resume=bool(args.resume), allow_backlog=args.allow_backlog,
                control_endpoint=args.control_endpoint,
                observe=lambda writer: RunObserver(scenario.observers, writer), sources=sources,
                stop=stop,
            )  # fmt: skip
    except Backlog as error:
        print(f"refused: {error}", file=sys.stderr)
        return REFUSED
    except Changed as error:
        print(f"reason: scenario-changed: {error}", file=sys.stderr)
        return USAGE
    except ControlError as error:
        print(f"unexpected: {error}", file=sys.stderr)
        return CHECK_FAILED
    except (ClientError, HttpError, LedgerError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return REFUSED
    stopped = ", stopped by SIGTERM" if result.stopped else ""
    print(f"run {result.run_id}: {result.calls} calls sent{stopped}")
    for mismatch in result.mismatches[:SHOWN]:
        print(f"unexpected: {mismatch}", file=sys.stderr)
    if len(result.mismatches) > SHOWN:
        print(f"unexpected: {len(result.mismatches) - SHOWN} more, see the ledger", file=sys.stderr)
    if result.unresolved:
        print(f"unresolved calls, see `reconcile`: {result.unresolved}", file=sys.stderr)
    return CHECK_FAILED if result.unresolved or result.mismatches else OK


@contextmanager
def stopped_by_sigterm() -> Iterator[Stop]:
    """A stop that SIGTERM sets while the block runs, in place of the default handler that ends the
    process at once. Only the main thread can set a handler, so elsewhere it is never set."""
    stop = Stop()
    if threading.current_thread() is not threading.main_thread():
        yield stop
        return
    previous = signal.signal(signal.SIGTERM, lambda *_: stop.set())
    try:
        yield stop
    finally:
        signal.signal(signal.SIGTERM, previous)


def _scenario(args: argparse.Namespace, directory: RunDir) -> Scenario | int:
    """The scenario of the file, or of the run directory's copy when resuming without a file, or
    an exit code."""
    if args.resume and args.file is None:
        if not directory.scenario.is_file():
            print(f"usage: run {args.resume} has no scenario.json", file=sys.stderr)
            return USAGE
        try:
            return Scenario.model_validate_json(directory.scenario.read_bytes())
        except ValidationError as error:
            print(f"reason: scenario-changed: {error.errors()[0]['msg']}", file=sys.stderr)
            return USAGE
    if args.file is None or not args.file.is_file():
        print("usage: a scenario file is required", file=sys.stderr)
        return USAGE
    document = read(args.file)
    findings = check(document)
    for finding in findings:
        print(finding.line(), file=sys.stderr)
    if any(not f.warning for f in findings):
        return CHECK_FAILED
    scenario, _ = parse(document)
    return scenario
