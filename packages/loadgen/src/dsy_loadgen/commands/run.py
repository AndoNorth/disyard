"""Submit a scenario to the dispatch API and write its ledger."""

import argparse

STUB = True
LANE = "C"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("args", nargs="*")


def run(args: argparse.Namespace) -> int:
    raise NotImplementedError
