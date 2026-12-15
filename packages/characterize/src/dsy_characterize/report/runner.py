"""`just characterize [--repeats N] [<point>]`: one point, or every point, end to end.

Order of refusals: usage (2) is judged before the cluster is touched, then the dispatch API's
`/readyz` and the preflight (4), then the point itself (3 while it is a stub). The shell wrapper
takes the cluster lock before this runs, so a run that queues behind another one never reaches it.
Each run watches the host and cluster for the environment flags (`flags.Observer`), and the runs of
a point are summarized in `<point>-<stamp>-summary/summary.json`: the median run, the spread, the
noisy flag and the flags of every run.
Exit 0 the raw data and measurements of every run are written, 2 usage, 3 a point is a stub,
4 refused: no cluster, the preflight, or runs of a point that cannot be compared (a summary of
different measurements, or a spread with no percentage), which the point's own code must fix.
"""

import json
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
from ..model import Flag, Measurement
from ..registry import REGISTRY, Context, Point, PointNotImplemented, PointRefused
from .flags import Observer
from .layout import RawPathError, RunFolder, data_dir, refuse_in_working_copy
from .repeats import RepeatError, summarize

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
    # A point that fixes its own repeats runs for hours, so a bare `characterize` leaves it out.
    return Args(
        points or [n for n in sorted(REGISTRY) if REGISTRY[n].repeats is None],
        repeats,
        validate_only,
    )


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
    observe: Callable[[RunFolder, str, int], Observer] = Observer,
    read_cache: Callable[[], int | None] = preflight.read_cache_entries,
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
    cores = checked.host.cores
    for name in args.points:
        # One stamp per point, so the runs of a point and its summary sort together.
        stamp = datetime.fromtimestamp(now(), UTC).strftime("%Y%m%dt%H%M%Sz")
        folders = []
        repeats = REGISTRY[name].repeats or args.repeats
        for repeat in range(1, repeats + 1):
            try:
                ready(endpoint)
            except HttpError as error:
                print(f"refused: {error}", file=sys.stderr)
                return EXIT_REFUSED
            folder = RunFolder(data, f"{name}-{stamp}-{repeat}")
            code = run_once(
                REGISTRY[name], folder, checked, preset, repeats, annotator, now, read_cache,
                observe(folder, preset, cores),
            )  # fmt: skip
            if code != EXIT_OK:
                return code
            folders.append(folder)
        try:
            summarize_point(RunFolder(data, f"{name}-{stamp}-summary"), folders)
        except RepeatError as error:
            print(f"refused: {error}", file=sys.stderr)
            return EXIT_REFUSED
    return EXIT_OK


def summarize_point(summary: RunFolder, runs: list[RunFolder]) -> None:
    """Keeps the median run, the spread and the flags of a point in `summary.json`, from what the
    runs wrote, so it can be made again from the raw data after the cluster is gone."""
    measured = [
        [
            Measurement.model_validate(m)
            for m in json.loads((r.path / "measurements.json").read_text())
        ]
        for r in runs
    ]
    result = summarize(measured)
    flags: set[Flag] = set(result.flags)
    for r in runs:
        flags.update(json.loads((r.path / "environment.json").read_text())["flags"])
    summary.path.mkdir(parents=True)
    summary.write_json(
        "summary.json",
        {
            "runs": [r.path.name for r in runs],
            "repeats": result.repeats.model_dump(),
            "flags": sorted(flags),
            "median": [m.model_dump() for m in result.median],
        },
    )
    print(
        f"{summary.path.name}: {result.repeats.runs} runs, median run {result.repeats.median_run}, "
        f"spread {result.repeats.spread_pct:.1f}%{' (noisy)' if result.repeats.noisy else ''}, "
        f"flags: {', '.join(sorted(flags)) or 'none'}"
    )


def run_once(
    point: Point,
    folder: RunFolder,
    checked: preflight.Result,
    preset: str,
    repeats: int,
    annotator: Annotator,
    now: Callable[[], float],
    read_cache: Callable[[], int | None],
    observer: Observer,
) -> int:
    folder.create()
    # The host, cache state and quiet check of the report header cannot be read again after the run.
    # The cache state is read for this run: an earlier repeat leaves the cache warm, and the kept
    # median run is often not the first. The point resets the cache between runs, not this code.
    entries = read_cache()
    cache_state = None if entries is None else "warm" if entries else "cold"
    folder.write_json(
        "preflight.json",
        {
            "host": checked.host,
            "cache_state": cache_state,
            "quiet_check": checked.quiet_check,
            "findings": checked.findings,
        },
    )
    # The run folder is the point's `data_dir`, so what a point keeps beside the raw data is
    # removed with it and never reaches the working copy.
    ctx = Context(preset=preset, repeats=repeats, data_dir=folder.path)
    # The window is what the collector reads, so it excludes the observer's own readings at each
    # end, which take tens of seconds on a cluster with many pods.
    observer.start()
    start = now()
    _annotate(annotator, f"{point.name} start", "start", start)
    stub = None
    try:
        raw = point.run(ctx)
    except PointNotImplemented as error:
        stub = error
    except (HttpError, PointRefused) as error:
        # Exit 1 is for a broken correctness invariant, so a cluster that went away is a refusal.
        # The folder stays: what the point wrote before the loss explains it.
        print(f"refused: {error}", file=sys.stderr)
        return EXIT_REFUSED
    finally:
        end = now()
        _annotate(annotator, f"{point.name} end", "end", end)
        observer.stop()
    if stub:
        # After the observer has stopped, which writes into the folder.
        shutil.rmtree(folder.path)
        print(stub, file=sys.stderr)
        return EXIT_NOT_IMPLEMENTED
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
