"""Measure the client's own ceiling."""

import argparse

STUB = True
LANE = "C"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("args", nargs="*")


def run(args: argparse.Namespace) -> int:
    raise NotImplementedError
