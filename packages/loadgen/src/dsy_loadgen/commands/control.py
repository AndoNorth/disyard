"""Pause, resume, cancel or terminate the jobs of a run."""

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from ..control import (
    BatchNotFound,
    ControlError,
    Controller,
    Executor,
    Outcome,
    ledger_jobs,
    sample,
)
from ..http import HttpError, request
from ..ledger import LedgerError, LedgerWriter, RunDir, batches, read
from ..models import Scenario
from ..observe import RunObserver
from ..reconcile import Reads
from ..status import ApiError

STUB = False
LANE = "K"
OK, CHECK_FAILED, USAGE, REFUSED = 0, 1, 2, 4
CONTROL_ENDPOINT = "127.0.0.1:18080"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("run", help="the run id")
    parser.add_argument("action", choices=["cancel", "pause", "resume", "terminate"])
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--batch", metavar="KEY", help="the batch key of one call")
    target.add_argument("--group", metavar="NAME", help="every call of a logical batch")
    target.add_argument("--job", metavar="ID", help="one job id")
    target.add_argument(
        "--sample", type=float, metavar="FRACTION", help="this share of the accepted jobs"
    )
    parser.add_argument(
        "--patch", metavar="TEMPLATE", type=Path,
        help="resume with this job template, a JSON file, as the patch; a resume only",
    )  # fmt: skip
    parser.add_argument("--seed", type=int, help="the seed of --sample")
    parser.add_argument("--endpoint", help="host:port of the dispatch API, default the run's own")
    parser.add_argument("--control-endpoint", default=CONTROL_ENDPOINT, help="host:port of control")


def _patched_targets(args, lines: list, executor: Executor, jobs: list) -> list[Outcome]:
    """A patch goes to each job on its own, since the API takes a template on a job resume only."""
    template = json.loads(args.patch.read_text())
    if args.job:
        chosen = [job for job in jobs if job.job_id == args.job]
    elif args.sample is not None:
        accepted = {
            e.job_id for e in lines if e.kind == "entry" and e.outcome == "accepted" and e.job_id
        }
        chosen = sample([job for job in jobs if job.job_id in accepted], args.sample, args.seed)
    else:
        keys = {
            r.batch_key
            for batch in batches(lines)
            for r in batch.requests[:1]
            if r.batch_key == args.batch or r.group == args.group
        }
        chosen = [job for job in jobs if job.batch_key in keys]
    if not chosen:
        raise LookupError("the ledger has no job for the target")
    return [executor.resume_patched(chosen, template, args.patch.name)]


def _targets(args, lines: list, executor: Executor, jobs: list) -> list[Outcome]:
    if args.patch:
        return _patched_targets(args, lines, executor, jobs)
    if args.batch or args.group:
        found = {}
        for batch in batches(lines):
            for request_line in batch.requests[:1]:
                if request_line.batch_key == args.batch or request_line.group == args.group:
                    found[request_line.batch_key] = request_line.tenant
        if not found:
            raise LookupError(f"the ledger has no call for {args.batch or args.group}")
        outcomes, missing = [], []
        for key, tenant in found.items():
            try:
                outcomes.append(executor.batch(tenant, key, args.action))
            except BatchNotFound as error:
                missing.append(error)
                print(f"skipped {key}: the API holds no such batch", file=sys.stderr)
        if missing and not outcomes:
            raise missing[0]
        return outcomes
    if args.job:
        chosen = [job for job in jobs if job.job_id == args.job]
        if not chosen:
            raise LookupError(f"the ledger has no accepted job {args.job}")
    else:
        accepted = {
            e.job_id for e in lines if e.kind == "entry" and e.outcome == "accepted" and e.job_id
        }
        chosen = sample([job for job in jobs if job.job_id in accepted], args.sample, args.seed)
    return [executor.jobs(chosen, args.action)]


def _observers(lines: list, directory: RunDir, writer: LedgerWriter) -> list[RunObserver]:
    """The observer the run's own scenario copy asks for, none when the copy cannot be read."""
    run_line = next((x for x in lines if x.kind == "run"), None)
    try:
        scenario = Scenario.model_validate_json(directory.scenario.read_bytes())
    except (OSError, ValidationError):
        return []
    observer = RunObserver(scenario.observers, writer)
    observer.attach({"run_id": directory.run_id, "points": run_line.points if run_line else []})
    return [observer]


def run(args: argparse.Namespace) -> int:
    directory = RunDir(args.run)
    if not directory.ledger.is_file():
        print(f"no ledger for run {args.run}: {directory.ledger}", file=sys.stderr)
        return USAGE
    if args.patch is not None:
        if args.action != "resume":
            print("--patch is given with resume only", file=sys.stderr)
            return USAGE
        try:
            if not isinstance(json.loads(args.patch.read_text()), dict):
                raise ValueError("not a JSON object")
        except (OSError, ValueError) as error:
            print(f"--patch {args.patch}: {error}", file=sys.stderr)
            return USAGE
    if args.sample is not None and not (0 < args.sample <= 1 and args.seed is not None):
        print("--sample takes a fraction above 0 and at most 1, and needs --seed", file=sys.stderr)
        return USAGE
    try:
        lines, _ = read(directory.ledger)
    except LedgerError as error:
        print(error, file=sys.stderr)
        return USAGE
    endpoint = args.endpoint or next((x.endpoint for x in lines if x.kind == "run"), None)
    if endpoint is None:
        print("the ledger has no run line, so pass --endpoint", file=sys.stderr)
        return USAGE
    base = f"http://{endpoint}"
    try:
        if request(f"{base}/readyz")[0] != 200:
            raise ApiError(f"{endpoint} is not ready")
        with LedgerWriter.open(directory.ledger) as writer:
            executor = Executor(
                lines, writer, directory, Controller(f"http://{args.control_endpoint}"),
                Reads(base, f"http://{args.control_endpoint}"),
                observers=_observers(lines, directory, writer),
            )  # fmt: skip
            outcomes = _targets(args, lines, executor, ledger_jobs(lines))
    except LookupError as error:
        print(error, file=sys.stderr)
        return USAGE
    except (HttpError, ApiError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return REFUSED
    except ControlError as error:
        print(f"refused: {error}", file=sys.stderr)
        return CHECK_FAILED
    total = Outcome()
    for outcome in outcomes:
        total.add(outcome)
    print(
        " ".join(
            f"{name}={total.counts[name]}" for name in ("applied", "requested", "noop", "refused")
        )
    )
    for code, n in sorted(total.refusals.items()):
        print(f"refused {code}: {n}")
    return OK
