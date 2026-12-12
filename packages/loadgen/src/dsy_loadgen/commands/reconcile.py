"""Classify each entry of a run's ledger against what the API shows."""

import argparse
import sys

from pydantic import ValidationError

from .. import verify
from ..http import HttpError, request
from ..ledger import LedgerError, LedgerWriter, RunDir, read
from ..models import Scenario
from ..reconcile import GRACE_S, POLL_S, Reads, Reconciler
from ..status import ApiError

STUB = False
LANE = "R"
OK, CHECK_FAILED, USAGE, REFUSED = 0, 1, 2, 4
CONTROL_ENDPOINT = "127.0.0.1:18080"
STORE_ENDPOINT = "http://127.0.0.1:8333"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("run", help="the run id")
    parser.add_argument("--endpoint", help="host:port of the dispatch API, default the run's own")
    parser.add_argument("--control-endpoint", default=CONTROL_ENDPOINT, help="host:port of control")
    parser.add_argument("--grace", type=float, default=GRACE_S, help="seconds before stuck or lost")
    parser.add_argument("--wait", action="store_true", help="poll until no job is in_progress")
    parser.add_argument(
        "--poll", type=float, default=POLL_S, help="seconds between polls of --wait"
    )
    parser.add_argument("--recover", action="store_true", help="resolve unknown entries")
    parser.add_argument(
        "--times",
        action="store_true",
        help="read the created_at and terminal_at of each job once it is seen ended",
    )
    parser.add_argument(
        "--verify", type=float, metavar="FRACTION", help="read this share of summaries"
    )
    parser.add_argument(
        "--store-endpoint", default=STORE_ENDPOINT, help="the object store, for --verify"
    )


def run(args: argparse.Namespace) -> int:
    directory = RunDir(args.run)
    if not directory.ledger.is_file():
        print(f"no ledger for run {args.run}: {directory.ledger}", file=sys.stderr)
        return USAGE
    if args.verify is not None and not 0 < args.verify <= 1:
        print("--verify takes a fraction above 0 and at most 1", file=sys.stderr)
        return USAGE
    try:
        lines, _ = read(directory.ledger)
    except LedgerError as error:
        print(error, file=sys.stderr)
        return USAGE
    endpoint = args.endpoint or next((x.endpoint for x in lines if x.kind == "run"), None)
    if endpoint is None:
        print("the ledger has no run line, so pass --endpoint", file=sys.stderr)
        return USAGE
    scenario, verifier = None, None
    try:
        if args.verify is not None:
            scenario = verify.check(lines, directory.path)
            verifier = verify.SummaryVerifier(
                scenario, lines, args.verify, verify.store_reader(args.store_endpoint)
            )
        elif directory.scenario.is_file():
            scenario = Scenario.model_validate_json(directory.scenario.read_bytes())
    except verify.Refused as refusal:
        print(f"reason: {refusal}", file=sys.stderr)
        return USAGE
    except (ImportError, KeyError, OSError) as error:
        print(f"refused: the object store cannot be read: {error!r}", file=sys.stderr)
        return REFUSED
    except ValidationError:
        pass
    base = f"http://{endpoint}"
    try:
        if request(f"{base}/readyz")[0] != 200:
            raise ApiError(f"{endpoint} is not ready")
        with LedgerWriter.open(directory.ledger) as writer:
            result = Reconciler(
                lines, Reads(base, f"http://{args.control_endpoint}"), scenario=scenario,
                grace_s=args.grace, writer=writer, verifier=verifier, run_dir=directory.path,
                times=args.times,
            ).run(wait=args.wait, recover=args.recover, poll_s=args.poll)  # fmt: skip
    except (HttpError, ApiError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return REFUSED
    report = result.model().model_dump_json(by_alias=True, exclude_none=True, indent=2)
    (directory.path / "reconcile.json").write_text(report + "\n")
    print(result.table())
    return CHECK_FAILED if result.failing() else OK
