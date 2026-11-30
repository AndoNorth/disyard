"""Run an aggregate-only job over the results of a run."""

import argparse
import sys

import dsy_keys
from pydantic import ValidationError

from .. import aggregate_only as agg
from .. import verify
from ..client import check_ready, now
from ..http import HttpError
from ..ledger import LedgerError, LedgerWriter, RunDir, read
from ..models import NoteLine, Scenario
from ..reconcile import Reads, SystemClock
from ..status import ApiError
from ..validate import limits_profile

STUB = False
LANE = "R"
OK, CHECK_FAILED, USAGE, REFUSED = 0, 1, 2, 4
DISPATCH_ENDPOINT = "127.0.0.1:18081"
CONTROL_ENDPOINT = "127.0.0.1:18080"
STORE_ENDPOINT = "http://127.0.0.1:8333"
POLL_S = 10.0
TIMEOUT_S = 3600.0
AGGREGATIONS = ("digest_list", "summary_stats")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("run", help="the run id")
    parser.add_argument("--endpoint", help="host:port of dispatch, default the run's own")
    parser.add_argument("--control-endpoint", default=CONTROL_ENDPOINT, help="host:port of control")
    parser.add_argument("--tenant", help="the tenant whose jobs are aggregated")
    parser.add_argument("--aggregation", choices=AGGREGATIONS, default="digest_list")
    parser.add_argument(
        "--verify", action="store_true", help="compare the job's summary.json with the expected one"
    )
    parser.add_argument("--poll", type=float, default=POLL_S, help="seconds between polls")
    parser.add_argument(
        "--timeout", type=float, default=TIMEOUT_S, help="seconds to wait for --verify"
    )
    parser.add_argument(
        "--store-endpoint", default=STORE_ENDPOINT, help="the object store, for --verify"
    )


def run(args: argparse.Namespace) -> int:
    directory = RunDir(args.run)
    if not directory.ledger.is_file() or not directory.scenario.is_file():
        print(f"no ledger and scenario for run {args.run}: {directory.path}", file=sys.stderr)
        return USAGE
    try:
        lines, _ = read(directory.ledger)
        scenario = Scenario.model_validate_json(directory.scenario.read_bytes())
        found = agg.jobs_of(lines, args.tenant)
    except (LedgerError, ValidationError, agg.AggregateError) as error:
        print(error, file=sys.stderr)
        return USAGE
    endpoint = args.endpoint or next((x.endpoint for x in lines if x.kind == "run"), None)
    if not found or endpoint is None:
        print(
            "the ledger holds no accepted job or no run line, so pass --endpoint", file=sys.stderr
        )
        return USAGE
    read_object = None
    try:
        if args.verify:
            verify.check(lines, directory.path, per_job_summary=False)
            read_object = verify.store_reader(args.store_endpoint)
    except verify.Refused as refusal:
        print(f"reason: {refusal}", file=sys.stderr)
        return USAGE
    except (ImportError, KeyError, OSError) as error:
        print(f"refused: the object store cannot be read: {error!r}", file=sys.stderr)
        return REFUSED
    tenant = next(iter(found.values()))[0].tenant
    base, clock = f"http://{endpoint}", SystemClock()
    reads = Reads(base, f"http://{args.control_endpoint}")
    key = f"{scenario.name}-{args.run}-{agg.BATCH_SUFFIX}"
    job_id = dsy_keys.job_id(tenant, f"{key}/0")
    try:
        check_ready(endpoint)
        jobs, rate = agg.read_jobs(reads, tenant, list(found), clock)
        print(rate.line())
        data, reference = agg.build(agg.index_entries(jobs), tenant, job_id)
        document = agg.template(reference, args.aggregation)
        sha = reference["sha256"]
        agg.check_template(document, limits_profile(scenario.platform))
        agg.upload(base, tenant, data, reference)
        answer = agg.submit(base, tenant, key, document, scenario)
        with LedgerWriter.open(directory.ledger) as writer:
            writer.append(
                NoteLine(
                    kind="note",
                    ts=now(),
                    run_id=args.run,
                    text=f"aggregate job {job_id} {answer['outcome']} over index {sha}",
                )  # fmt: skip
            )
        print(f"aggregate job {job_id} {answer['outcome']}: {len(found)} jobs, index {sha}")
        if not args.verify:
            return OK
        job = agg.wait_for(reads, tenant, job_id, clock, args.poll, args.timeout)
        wrong = agg.verdict(
            job, agg.expected_summary(args.aggregation, scenario, found), read_object
        )
    except agg.AggregateError as error:
        print(f"failed: {error}", file=sys.stderr)
        return CHECK_FAILED
    except (HttpError, ApiError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return REFUSED
    if wrong is not None:
        print(f"unexpected: {wrong}", file=sys.stderr)
        return CHECK_FAILED
    print("summary matches the expected one")
    return OK
