"""Renders the Markdown report of a run: expected beside observed, the bound with its inputs, the
`over` flag and the links.

A record made with shortened timeouts while a lane was being built is refused.

Usage: python -m dsy_faults.report RUN_DIR [-o FILE]
"""

import argparse
import sys
from itertools import zip_longest
from pathlib import Path

from .errors import FaultsError
from .record import read
from .scenario import Record


class ReportRefused(FaultsError):
    """A record the report will not show."""


def _cell(text: str | None) -> str:
    return (text or "").replace("\\", "\\\\").replace("|", "\\|").replace("\n", " ")


def _record(record: Record) -> list[str]:
    recovery = record.durations.recovery_s
    lines = [
        f"## {record.id}: {record.verdict}",
        "",
        f"Preset {record.preset} on {record.host} at {record.sha}.",
        "",
        "| Expected | Observed |",
        "| --- | --- |",
        *(f"| {_cell(e)} | {_cell(o)} |" for e, o in zip_longest(record.expected, record.observed)),
        "",
        "Invariants: "
        + (
            ", ".join(
                f"{k} {'held' if v else 'BROKEN'}" for k, v in sorted(record.invariants.items())
            )
            or "none declared"
        )
        + ".",
        "",
        f"Recovery: {'none' if recovery is None else f'{recovery:g} s'}"
        f" of {record.durations.total_s:g} s in all.",
        f"Bound: {record.bound.value_s:g} s"
        + (
            ", **over**: the recovery is above it (flagged, not a failure)."
            if record.bound.over
            else ", not exceeded."
        ),
        "",
        "| Bound input | Value | Estimate | Source |",
        "| --- | --- | --- | --- |",
        *(
            f"| {_cell(name)} | {i.value:g} | {'yes' if i.estimate else 'no'} | {_cell(i.source)} |"
            for name, i in record.bound.inputs.items()
        ),
        "",
    ]
    for label, url in (("Trace", record.trace_url), ("Dashboard", record.dashboard_url)):
        if url:
            lines.append(f"{label}: <{url}>")
    return [*lines, ""]


def render(records: list[Record]) -> str:
    for record in records:
        if record.rehearsal:
            raise ReportRefused(
                f"{record.id} is a rehearsal record, made with shortened timeouts, "
                "and is not reported"
            )
    counts = {v: sum(r.verdict == v for r in records) for v in ("pass", "fail", "not_reachable")}
    lines = [
        "# Failure scenario report",
        "",
        f"{len(records)} scenarios: {counts['pass']} pass, {counts['fail']} fail, "
        f"{counts['not_reachable']} not reachable.",
        "",
    ]
    for record in records:
        lines += _record(record)
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dsy_faults.report")
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    args = parser.parse_args(argv)
    files = sorted(args.run_dir.glob("*.json"))
    if not files:
        print(f"usage: no records in {args.run_dir}", file=sys.stderr)
        return 2
    try:
        text = render([read(f) for f in files])
    except ReportRefused as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        return 1
    if args.output:
        args.output.write_text(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
