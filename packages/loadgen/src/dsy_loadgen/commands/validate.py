"""Check a scenario file against the contract and the platform profile."""

import argparse
import sys
from pathlib import Path

from ..scenario import read
from ..validate import check

STUB = False
LANE = "S"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("file", type=Path, help="a YAML or JSON scenario")


def run(args: argparse.Namespace) -> int:
    if not args.file.is_file():
        print(f"usage: {args.file} is not a file", file=sys.stderr)
        return 2
    findings = check(read(args.file))
    for finding in findings:
        print(finding.line(), file=sys.stderr)
    if any(not f.warning for f in findings):
        return 1
    print(f"ok: {args.file}")
    return 0
