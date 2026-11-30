"""Classify each ledger entry against what the API shows."""

import argparse

STUB = True
LANE = "R"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("args", nargs="*")


def run(args: argparse.Namespace) -> int:
    raise NotImplementedError
