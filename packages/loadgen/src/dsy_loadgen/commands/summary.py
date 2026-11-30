"""Summarise a run's ledger, offline."""

import argparse
import sys

from ..ledger import LedgerError, Reading, RunDir
from ..summary import summarize, table

STUB = False
LANE = "R"
OK, USAGE = 0, 2


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("run", help="the run id")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON")


def run(args: argparse.Namespace) -> int:
    ledger = RunDir(args.run).ledger
    if not ledger.is_file():
        print(f"no ledger for run {args.run}: {ledger}", file=sys.stderr)
        return USAGE
    reading = Reading(ledger)
    try:
        summary = summarize(args.run, reading)
    except LedgerError as error:
        print(error, file=sys.stderr)
        return USAGE
    if reading.truncated is not None:
        print(
            f"warning: the last line is cut and was skipped: {reading.truncated!r}", file=sys.stderr
        )
    print(summary.model_dump_json(indent=2, exclude_none=True) if args.json else table(summary))
    return OK
