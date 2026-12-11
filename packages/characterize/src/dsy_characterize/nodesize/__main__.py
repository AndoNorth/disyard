"""`python -m dsy_characterize.nodesize`: the rows of the Temporal-only node-size table.

`--list` names the rows. A run takes the rows one at a time, writes each report, its Markdown and
its `.detail.md` (the row's own account) to `--out` and the raw series to the data directory, and
exits 1 when a row fails the issue: it neither completed nor stalled, or it has both a first
limit and a completed status. Optional rows
are recorded as `not_run` unless `--optional` asks for them.
"""

import argparse
import sys
from pathlib import Path

from ..harness.result import summary
from ..harness.temporal import ROOT
from ..report.render import render
from .render import render_report, table_row
from .rows import ROWS, by_id
from .run import Outcome, host_report_base, not_run, problems, report_json, run, write_raw

DEFAULT_OUT = ROOT / "docs/characterization"
SKIPPED = "optional row, not run: host time went to the six required rows"


def _write(outcome: Outcome, out: Path) -> None:
    run_id = outcome.report.header.run_id
    (out / f"{run_id}.json").write_text(report_json(outcome.report))
    (out / f"{run_id}.md").write_text(render(outcome.report))
    # Beside the report, not instead of it: the check compares the .md with the generic render, so
    # the row's stall evidence lives in a file it does not read.
    (out / f"{run_id}.detail.md").write_text(render_report(outcome))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dsy_characterize.nodesize")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--row", action="append", default=[], help="a row id, repeatable")
    ap.add_argument("--optional", action="store_true", help="run the optional rows too")
    ap.add_argument("--jobs", type=int, default=100_000)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args(argv)
    if args.list:
        for r in ROWS:
            print(f"{r.id}{' (optional)' if r.optional else ''}: {r.variant}")
        return 0
    try:
        chosen = [by_id(i) for i in args.row] or list(ROWS)
    except KeyError as error:
        print(error, file=sys.stderr)
        return 2
    args.out.mkdir(parents=True, exist_ok=True)
    failed: list[str] = []
    lines = []
    for spec in chosen:
        if spec.optional and not (args.optional or args.row):
            outcome = Outcome(spec, not_run(spec, SKIPPED, host_report_base(spec)), None)
        else:
            print(f"row {spec.id}: {spec.variant}", flush=True)
            outcome = run(spec, args.jobs)
            raw = write_raw(outcome)
            print(f"raw data: {raw}" if raw else "not run", flush=True)
        _write(outcome, args.out)
        failed += problems(spec, outcome.result)
        lines.append(table_row(outcome.report, spec))
        print(lines[-1], flush=True)
        if outcome.result:
            print(summary(outcome.result), flush=True)
    for problem in failed:
        print(f"FAIL: {problem}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
