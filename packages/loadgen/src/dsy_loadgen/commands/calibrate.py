"""Measure the client's own ceiling."""

import argparse
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from ..arrival import read_depth
from ..calibrate import measure, result, scenario
from ..client import (
    API_CONTRACT,
    ClientError,
    Submitter,
    Templates,
    batch_key,
    check_ready,
    git_sha,
)
from ..control import ControlError, Controller, Executor
from ..http import HttpError, request
from ..ledger import LedgerError, LedgerWriter, RunDir, read
from ..models import Ceiling, RunLine
from ..reconcile import Reads
from ..status import ApiError
from ..testing import FakeApi
from .run import DISPATCH_ENDPOINT, new_run_id

STUB = False
LANE = "C"
OK, CHECK_FAILED, USAGE, REFUSED = 0, 1, 2, 4
CONTROL_ENDPOINT = "127.0.0.1:18080"
OUTPUT = "calibrate.json"
NULL_START_PER_S = 2000.0
API_START_PER_S = 200.0
TENANT = "acme"


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--api", action="store_true", help="also drive the deployed API")
    parser.add_argument("--run-id", help="the run's name, default the UTC time and 6 hex digits")
    parser.add_argument("--endpoint", default=DISPATCH_ENDPOINT, help="host:port of dispatch")
    parser.add_argument("--control-endpoint", default=CONTROL_ENDPOINT, help="host:port of control")
    parser.add_argument("--tenant", default=TENANT, help="the tenant --api submits as")
    parser.add_argument("--entries-per-call", type=int, default=1000, help="entries of a call")


def _null(run_id: str, entries_per_call: int) -> Ceiling:
    """The ceiling against the null server, with a ledger that is thrown away."""
    with FakeApi(null=True, tenants=(TENANT,)) as api, tempfile.TemporaryDirectory() as root:
        directory = RunDir(run_id, Path(root))
        with LedgerWriter.open(directory.ledger) as ledger:
            submitter = Submitter(
                scenario(TENANT), run_id, api.dispatch_endpoint, ledger,
                Templates(scenario(TENANT)),
            )  # fmt: skip
            return measure(submitter, TENANT, entries_per_call, NULL_START_PER_S)


def _api(args: argparse.Namespace, run_id: str, directory: RunDir) -> Ceiling:
    """The ceiling against the API, then a cancel of every batch it submitted."""
    sc = scenario(args.tenant)
    templates = Templates(sc)
    started = datetime.now(UTC)
    digest = directory.write_scenario(sc.model_dump(mode="json", by_alias=True))
    with LedgerWriter.open(directory.ledger) as ledger:
        ledger.append(
            RunLine(
                kind="run", ts=started, run_id=run_id, scenario=sc.name, scenario_sha256=digest,
                templates=templates.hashes(None), seed=sc.seed, git_sha=git_sha(),
                api_contract=API_CONTRACT, endpoint=args.endpoint, started=started,
            )
        )  # fmt: skip
        submitter = Submitter(sc, run_id, args.endpoint, ledger, templates)
        found = measure(submitter, args.tenant, args.entries_per_call, API_START_PER_S)
        keys = [batch_key(sc.name, run_id, call.call_index) for call in submitter.sent]
    base = f"http://{args.endpoint}"
    began = time.perf_counter()
    read_depth(lambda path: request(base + path), args.tenant, ["standard"])
    found.depth_read_s = time.perf_counter() - began
    control = f"http://{args.control_endpoint}"
    lines, _ = read(directory.ledger)
    with LedgerWriter.open(directory.ledger) as ledger:
        executor = Executor(lines, ledger, directory, Controller(control), Reads(base, control))
        for key in keys:
            executor.batch(args.tenant, key, "cancel")
    return found


def run(args: argparse.Namespace) -> int:
    run_id = args.run_id or new_run_id()
    if "/" in run_id or args.entries_per_call < 1:
        print("usage: a usable run id and entries per call of at least 1", file=sys.stderr)
        return USAGE
    directory = RunDir(run_id)
    if directory.ledger.exists():
        print(f"usage: run {run_id} exists", file=sys.stderr)
        return USAGE
    try:
        if args.api:
            check_ready(args.endpoint)
        null = _null(run_id, args.entries_per_call)
        api = _api(args, run_id, directory) if args.api else None
    except (ClientError, HttpError, LedgerError, ApiError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return REFUSED
    except ControlError as error:
        print(f"refused: {error}", file=sys.stderr)
        return CHECK_FAILED
    report = result(run_id, null, api)
    directory.create()
    (directory.path / OUTPUT).write_text(report.model_dump_json(indent=2) + "\n")
    print(f"host: {report.host.cpu_model}, {report.host.cpu_count} cpus")
    for name, found in (("null", null), ("api", api)):
        if found:
            print(
                f"{name}: entries_per_s={found.entries_per_s:.1f} "
                f"calls_per_s={found.calls_per_s:.2f} samples={found.samples}"
            )
    if api and api.depth_read_s is not None:
        print(f"api: depth_read_s={api.depth_read_s:.4f}")
    print(f"wrote {directory.path / OUTPUT}")
    return OK
