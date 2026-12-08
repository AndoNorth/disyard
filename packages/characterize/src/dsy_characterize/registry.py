"""Characterization points by name: `python -m dsy_characterize <point>` runs one, `--list` names
them all.

A point is a function `run(ctx) -> raw` that drives the system and a function
`measure(raw) -> measurements` that turns what it saw into the measurements of a report. A point
that is not built yet is registered as a stub that names the issue that owns it, so a caller
never mistakes it for a pass.
"""

import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .model import Measurement

EXIT_USAGE = 2
EXIT_NOT_IMPLEMENTED = 3


@dataclass(frozen=True)
class Context:
    preset: str
    repeats: int
    data_dir: Path


class PointNotImplemented(Exception):
    def __init__(self, owner: int):
        super().__init__(f"not implemented: owned by #{owner}")
        self.owner = owner


@dataclass(frozen=True)
class Point:
    name: str
    owner: int
    run: Callable[[Context], Any]
    measure: Callable[[Any], list[Measurement]]


REGISTRY: dict[str, Point] = {}


def register(
    name: str,
    *,
    owner: int,
    run: Callable[[Context], Any],
    measure: Callable[[Any], list[Measurement]],
) -> Point:
    if name in REGISTRY:
        raise ValueError(f"point {name!r} is already registered, by issue #{REGISTRY[name].owner}")
    point = Point(name, owner, run, measure)
    REGISTRY[name] = point
    return point


def register_stub(name: str, *, owner: int) -> Point:
    def run(ctx: Context) -> Any:
        raise PointNotImplemented(owner)

    def measure(raw: Any) -> list[Measurement]:
        raise PointNotImplemented(owner)

    return register(name, owner=owner, run=run, measure=measure)


# Building a point replaces its stub with a register call.
for _name, _owner in [
    ("compile", 1046),
    ("aggregate", 1046),
    ("caps", 1047),
    ("controlplane", 1047),
    ("footprint", 1048),
    ("nodesize-platform", 1050),
]:
    register_stub(_name, owner=_owner)


def main(argv: list[str]) -> int:
    if argv == ["--list"]:
        print("\n".join(sorted(REGISTRY)))
        return 0
    if len(argv) != 1 or argv[0].startswith("-"):
        print("usage: python -m dsy_characterize --list | <point>", file=sys.stderr)
        return EXIT_USAGE
    point = REGISTRY.get(argv[0])
    if point is None:
        print(
            f"unknown point {argv[0]!r}, python -m dsy_characterize --list names them",
            file=sys.stderr,
        )
        return EXIT_USAGE
    ctx = Context(preset="ci", repeats=3, data_dir=Path.cwd())
    try:
        point.measure(point.run(ctx))
    except PointNotImplemented as stub:
        print(stub, file=sys.stderr)
        return EXIT_NOT_IMPLEMENTED
    return 0


# Imported last: a point module registers itself with `register`, defined above.
from . import points  # noqa: E402, F401
