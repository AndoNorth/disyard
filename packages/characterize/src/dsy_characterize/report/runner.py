"""`just characterize [--repeats N] [<point>]`: one point, or every point, end to end.

Order of refusals: usage (2) is judged before the cluster is touched, then the dispatch API's
`/readyz` and the preflight (4), then the point itself (3 while it is a stub). The shell wrapper
takes the cluster lock before this runs, so a run that queues behind another one never reaches it.
Exit 0 the raw data and measurements of every run are written, 2 usage, 3 a point is a stub,
4 refused.
"""

import os
import shutil
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from dsy_loadgen.client import check_ready
from dsy_loadgen.http import HttpError
from dsy_loadgen.observe import Annotator, Unavailable

from ..harness import preflight
from ..registry import REGISTRY, Context, Point, PointNotImplemented
from .layout import RawPathError, RunFolder, data_dir, refuse_in_working_copy

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_NOT_IMPLEMENTED = 3
EXIT_REFUSED = 4

USAGE = "usage: characterize [--repeats N] [<point>] | --list"
DEFAULT_REPEATS = 3
# What a characterization run asks of the host in the preflight: the disk for 100,000 jobs, and one
# hour between exports, far inside the shortest retention window.
PREFLIGHT_JOBS = 100_000
PREFLIGHT_RUN_S = 3600.0


class UsageError(Exception):
    pass


@dataclass(frozen=True)
class Args:
    points: list[str]
    repeats: int
    validate_only: bool


def parse(argv: list[str]) -> Args:
    repeats = DEFAULT_REPEATS
    validate_only = False
    points: list[str] = []
    rest = iter(argv)
    for arg in rest:
        if arg == "--validate":
            validate_only = True
        elif arg == "--repeats":
            value = next(rest, "")
            if not value.isdigit() or int(value) < 1:
                raise UsageError(f"--repeats takes a positive integer, not {value!r}")
            repeats = int(value)
        elif arg.startswith("-") or points:
            raise UsageError(f"unexpected argument {arg!r}")
        else:
            points.append(arg)
    for name in points:
        if name not in REGISTRY:
            raise UsageError(
                f"unknown point {name!r}, `just characterize --list` names them: "
                + ", ".join(sorted(REGISTRY))
            )
    return Args(points or sorted(REGISTRY), repeats, validate_only)


def dispatch_endpoint(env: dict[str, str] | None = None) -> str:
    """`DSY_LOAD_API` (`<dispatch>,<control>`) as `just load-test` reads it, else the host map."""
    env = os.environ if env is None else env
    return env.get("DSY_LOAD_API", "").split(",")[0] or preflight.dispatch_endpoint()


def main(
    argv: list[str],
    *,
    annotator: Annotator | None = None,
    ready: Callable[[str], None] = check_ready,
    run_preflight: Callable[[str], preflight.Result] | None = None,
    now: Callable[[], float] = time.time,
) -> int:
    try:
        args = parse(argv)
    except UsageError as error:
        print(f"{error}\n{USAGE}", file=sys.stderr)
        return EXIT_USAGE
    try:
        data = refuse_in_working_copy(data_dir())
    except RawPathError as error:
        print(f"usage: {error}", file=sys.stderr)
        return EXIT_USAGE
    if args.validate_only:
        return EXIT_OK

    preset = os.environ.get("DSY_PRESET", "ci")
    endpoint = dispatch_endpoint()
    try:
        ready(endpoint)
    except HttpError as error:
        print(f"refused: {error}", file=sys.stderr)
        return EXIT_REFUSED
    checked = (run_preflight or _preflight)(preset)
    for finding in checked.findings:
        if finding.status != "ok":
            label = "refused" if finding.status == "fail" else finding.status.replace("_", " ")
            print(f"{label}: {finding.id}: {finding.detail}", file=sys.stderr)
    if checked.failures:
        return EXIT_REFUSED

    annotator = annotator or Annotator()
    for name in args.points:
        for repeat in range(1, args.repeats + 1):
            try:
                ready(endpoint)
            except HttpError as error:
                print(f"refused: {error}", file=sys.stderr)
                return EXIT_REFUSED
            stamp = datetime.fromtimestamp(now(), UTC).strftime("%Y%m%dt%H%M%Sz")
            code = run_once(
                REGISTRY[name], RunFolder(data, f"{name}-{stamp}-{repeat}"), checked, preset,
                args.repeats, annotator, now,
            )  # fmt: skip
            if code != EXIT_OK:
                return code
    return EXIT_OK


def run_once(
    point: Point,
    folder: RunFolder,
    checked: preflight.Result,
    preset: str,
    repeats: int,
    annotator: Annotator,
    now: Callable[[], float],
) -> int:
    folder.create()
    # The host, cache state and quiet check of the report header cannot be read again after the run.
    folder.write_json(
        "preflight.json",
        {
            "host": checked.host,
            "cache_state": checked.cache_state,
            "quiet_check": checked.quiet_check,
            "findings": checked.findings,
        },
    )
    # The run folder is the point's `data_dir`, so what a point keeps beside the raw data is
    # removed with it and never reaches the working copy.
    ctx = Context(preset=preset, repeats=repeats, data_dir=folder.path)
    start = now()
    _annotate(annotator, f"{point.name} start", "start", start)
    try:
        raw = point.run(ctx)
    except PointNotImplemented as stub:
        shutil.rmtree(folder.path)
        print(stub, file=sys.stderr)
        return EXIT_NOT_IMPLEMENTED
    except HttpError as error:
        # Exit 1 is for a broken correctness invariant, so a cluster that went away is a refusal.
        # The folder stays: what the point wrote before the loss explains it.
        print(f"refused: {error}", file=sys.stderr)
        return EXIT_REFUSED
    finally:
        end = now()
        _annotate(annotator, f"{point.name} end", "end", end)
    folder.write_json("window.json", {"point": point.name, "start": start, "end": end})
    folder.write_json("raw.json", raw)
    folder.write_json("measurements.json", point.measure(raw))
    print(f"{point.name}: raw data and measurements in {folder.path}")
    return EXIT_OK


def _annotate(annotator: Annotator, text: str, tag: str, at: float) -> None:
    try:
        annotator.annotate(text, ["characterize", tag], at)
    except Unavailable as error:
        print(f"warning: no Grafana annotation: {error}", file=sys.stderr)


def _preflight(preset: str) -> preflight.Result:
    return preflight.evaluate(
        preflight.read_probe(preset, PREFLIGHT_JOBS, PREFLIGHT_RUN_S, PREFLIGHT_RUN_S)
    )
