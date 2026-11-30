"""Print the schedule or policy hash of a scenario."""

import argparse
import sys
from pathlib import Path

from ..arrival import schedule
from ..scenario import parse, read
from ..validate import check

STUB = False
LANE = "C"
OK, CHECK_FAILED, USAGE = 0, 1, 2


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("file", type=Path, help="a YAML or JSON scenario")


def run(args: argparse.Namespace) -> int:
    if not args.file.is_file():
        print(f"usage: {args.file} is not a file", file=sys.stderr)
        return USAGE
    document = read(args.file)
    findings = check(document)
    for finding in findings:
        print(finding.line(), file=sys.stderr)
    if any(not f.warning for f in findings):
        return CHECK_FAILED
    scenario, _ = parse(document)
    lines, _ = schedule(scenario)
    print("\n".join(lines))
    return OK
