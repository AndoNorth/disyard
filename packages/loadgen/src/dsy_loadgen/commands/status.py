"""Show a run's counts per status from the API."""

import argparse
import json
import sys

from ..http import HttpError, request
from ..ledger import LedgerError, LedgerWriter, RunDir, read
from ..status import ApiError, read_status, table

STUB = False
LANE = "R"
OK, USAGE, REFUSED = 0, 2, 4


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("run", help="the run id")
    parser.add_argument("--endpoint", help="host:port of the dispatch API, default the run's own")
    parser.add_argument("--jobs", action="store_true", help="page the jobs, log each change")
    parser.add_argument("--json", action="store_true", help="print the status as JSON")


def run(args: argparse.Namespace) -> int:
    directory = RunDir(args.run)
    if not directory.ledger.is_file():
        print(f"no ledger for run {args.run}: {directory.ledger}", file=sys.stderr)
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
    base = f"http://{endpoint}"
    try:
        if request(f"{base}/readyz")[0] != 200:
            raise ApiError(f"{endpoint} is not ready")
        if args.jobs:
            with LedgerWriter.open(directory.ledger) as writer:
                status = read_status(base, lines, writer)
        else:
            status = read_status(base, lines)
    except (HttpError, ApiError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return REFUSED
    print(json.dumps(status.as_dict(), indent=2) if args.json else table(status))
    return OK
