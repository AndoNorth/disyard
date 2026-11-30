"""Run an aggregate-only job over the results of a run."""

import argparse

STUB = True
LANE = "R"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("args", nargs="*")


def run(args: argparse.Namespace) -> int:
    raise NotImplementedError
