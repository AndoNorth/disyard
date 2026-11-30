"""Check a scenario file against the contract and the profile."""

import argparse

STUB = True
LANE = "S"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("args", nargs="*")


def run(args: argparse.Namespace) -> int:
    raise NotImplementedError
