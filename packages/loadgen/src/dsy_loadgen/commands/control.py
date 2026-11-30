"""Pause, resume or cancel the jobs of a run."""

import argparse

STUB = True
LANE = "K"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("args", nargs="*")


def run(args: argparse.Namespace) -> int:
    raise NotImplementedError
