"""`python -m dsy_characterize.nodesize.table`: writes `docs/characterization/node-sizes.md` from
the committed reports of the node-size rows, so each cell of the table is the value of its report.

A row of `rows.ROWS` is found by its point in the reports' folder; a row with no report is an
error and never a missing line. The whole-platform row is recorded as `not_run` until a report
of `nodesize-platform` exists. What the rows show and the experiments not run are data of this
file, written from the findings of spike S3b and of the committed reports.
"""

import json
import re
import sys
from pathlib import Path

import yaml

from ..harness.temporal import ROOT
from ..model import Report
from .render import table_row
from .rows import ROWS, RowSpec

DOCS = ROOT / "docs/characterization"
TABLE = "node-sizes.md"
SOAK_PRESET = ROOT / "deploy/presets/soak.yaml"
PLATFORM_POINT = "nodesize-platform"
PLATFORM_VARIANT = "whole platform on preset soak, 16 h window at full load"
PLATFORM_REASON = (
    "the whole-platform row of N.2 (#1050) has not run, and at the measured rates its "
    "100,000 jobs take more than the 16 to 31 h the spec estimated"
)

INTRO = (
    "Temporal-only rows: the memory a Temporal and a Postgres container need for 100,000 jobs, "
    "measured on the harness (`python -m dsy_characterize.nodesize`) with 100 jobs in flight, "
    "512 history shards, one run per row, Temporal at 1 CPU and Postgres at 1 CPU.\n"
    "Each row links to its report in the [baseline contract](../../contracts/baseline/README.md) "
    "format.\n"
    "The last row is the whole platform on preset `soak`{tail}"
)

FOOTNOTE = (
    "In the Temporal-only rows peak memory is anonymous memory of the container's cgroup, and "
    "Postgres has 1 GiB of memory except in the last required row, where it has 512 MiB.\n"
    "Spike S3b's figures are printed for the reader: a different host, so no row is checked "
    "against them ([spike](../delivery/spikes/temporal.md))."
)

# What the rows show: written from the committed reports and the spike's findings, not computed.
FINDINGS = (
    "With Temporal's default cache keys the container wedges at 2 GiB and at 3 GiB: "
    "`memory.events` `max` begins to rise, throughput crawls, and the detector names "
    "`memory_stall` a few minutes later. `OOMKilled` stayed false.",
    "The history cache cap alone also wedged a 2 GiB container, late: `max` first rose at 81,956 "
    "jobs, and the detector fired only when the last job was the one left in flight, at 99,999 "
    "jobs done. The throughput had already crawled for about 17 minutes, so the row counts as "
    "stalled and not as a pass.",
    "With both keys capped, 2 GiB and 1 GiB complete 100,000 jobs with 0 failed, with Temporal's "
    "peak memory near 660 MiB. Postgres at 512 MiB also completes, so the sixth row found no "
    "Postgres memory limit; Postgres' anonymous memory stayed under 175 MiB in every row.",
    "Rates here (23 to 26 jobs per second) are lower than spike S3b's (30 to 34), on a host with "
    "more memory; both runs used a 50 ms task, so only the order of the rows is comparable.",
)

# Each is listed because the epic's closing section or the spike names it as left out.
LATER_EXPERIMENTS = (
    ("`history.cacheTTL` as an alternative to the entry cap", "spike S3b did not test it"),
    (
        "split service pods, one pod per Temporal service",
        "the harness runs the services in one "
        "process, so per-service limits are inferred from the heap profile",
    ),
    (
        "larger payloads",
        "the harness task is a 50 ms sleep with payloads of about 400 bytes, so "
        "retained bytes per workflow will grow with real payloads",
    ),
)

# Each is a variable a finding of the spike or a row fixes, so a row varying it would not add one.
NOT_WORTH_VARYING = (
    (
        "history shard count",
        "it cannot change on an existing cluster, so the chart default of 512 "
        "is fixed (spike S3b, finding 8)",
    ),
    (
        "history retention",
        "it does not drive the memory growth, the caches do (spike S3b, finding 2)",
    ),
    (
        "Postgres memory below 512 MiB",
        "its anonymous memory stayed under 175 MiB in every row, "
        "so the sixth row found no limit to size",
    ),
)


class MissingReport(Exception):
    """A row of the table with no report in the folder."""


def report_for(docs: Path, spec: RowSpec) -> Path:
    # The sha suffix ends the name, so a row's id that begins another row's is not matched by it.
    pattern = re.compile(
        rf"\d{{4}}-\d{{2}}-\d{{2}}-harness-{re.escape(spec.point)}-[0-9a-f]{{8}}\.json"
    )
    found = sorted(p for p in docs.iterdir() if pattern.fullmatch(p.name))
    if not found:
        raise MissingReport(f"row {spec.id}: no report `*-harness-{spec.point}-*.json` in {docs}")
    return found[-1]


def load(path: Path) -> Report:
    return Report.model_validate(json.loads(path.read_text()))


def lowest_available_mib(report_json: Path) -> float | None:
    detail = report_json.with_suffix(".detail.md")
    if not detail.is_file():
        return None
    found = re.search(r"lowest ([\d,.]+) MiB", detail.read_text())
    return float(found.group(1).replace(",", "")) if found else None


def has_platform_report(docs: Path) -> bool:
    return any(docs.glob(f"*-soak-{PLATFORM_POINT}-*.json"))


def platform_tail(docs: Path) -> str:
    if not has_platform_report(docs):
        return ", which is not run yet."
    return (
        ": its cells are the whole platform's, not Temporal's, and "
        "[points.md](points.md#nodesize-platform) says what each holds."
    )


def platform_row(docs: Path) -> str:
    found = sorted(docs.glob(f"*-soak-{PLATFORM_POINT}-*.json"))
    if found:
        report = load(found[-1])
        link = f"[{report.header.run_id}]({report.header.run_id}.md)"
        row = report.rows[0]
        fmt = lambda v: "n/a" if v is None else f"{v:,.0f}" if v >= 100 else f"{round(v, 2)}"  # noqa: E731
        limit = (
            f"{row.first_limit.component} {row.first_limit.signal}" if row.first_limit else "none"
        )
        return (
            f"| {PLATFORM_VARIANT} | {row.result} | {fmt(row.jobs_per_s)} | "
            f"{fmt(row.peak_memory_mib)} | {fmt(row.peak_disk_mib)} | {limit} | {link} | none |"
        )
    reason = f"not_run: {PLATFORM_REASON}"
    return f"| {PLATFORM_VARIANT} | {reason} | n/a | n/a | n/a | none | none | none |"


def spike_cell(spec: RowSpec) -> str:
    if spec.spike is None:
        return "none"
    rate = f", {spec.spike.jobs_per_s} jobs/s" if spec.spike.jobs_per_s else ""
    return f"{spec.spike.outcome}{rate}"


def host_statement(docs: Path, reports: list[tuple[Path, Report]], preset: dict) -> list[str]:
    classes = sorted({r.header.host_class for _, r in reports})
    host = reports[0][1].header.host
    flagged = lambda flag: sum(1 for _, r in reports if flag in r.flags)  # noqa: E731
    lows = [v for p, _ in reports if (v := lowest_available_mib(p)) is not None]
    cpus = sum(n["count"] * n["cpus"] for n in preset["nodes"])
    cpus += preset["obs_stack"]["cpus"] - next(
        n["cpus"] for n in preset["nodes"] if n["role"] == "obs"
    )
    out = [
        f"- Host class of the harness rows: {', '.join(f'`{c}`' for c in classes)} "
        f"({host.cpu_model}, {host.cores} cores, {host.ram_mib:,} MiB), one WSL2 host for all "
        f"{len(reports)} rows.",
        f"- Memory pressure: the `memory_pressure` flag is set on {flagged('memory_pressure')} of "
        f"{len(reports)} reports"
        + (
            f"; the lowest host memory available at any sample was {min(lows):,.0f} MiB."
            if lows
            else "."
        ),
        f"- CPU oversubscription: the `cpu_oversubscribed` flag is set on "
        f"{flagged('cpu_oversubscribed')} of {len(reports)} reports; Temporal and Postgres have "
        f"1 CPU each of {host.cores}.",
        f"- Other work on the daemon: the `shared_daemon` flag is set on "
        f"{flagged('shared_daemon')} "
        f"of {len(reports)} reports.",
        f"- Whole-platform row: preset `soak` takes {cpus:g} CPUs and {preset['obs_memory_mib']:,} "
        "MiB with observability on, on the same machine"
        + (
            "; its report is linked in the last row."
            if has_platform_report(docs)
            else "; it has no report yet."
        ),
    ]
    return out


def render_table(docs: Path = DOCS, preset_file: Path = SOAK_PRESET) -> str:
    loaded = [(report_for(docs, spec), spec) for spec in ROWS]
    reports = [(path, load(path)) for path, _ in loaded]
    lines = [
        "# Node-size table",
        "",
        INTRO.format(tail=platform_tail(docs)),
        "",
        "| Variant | Result | Jobs per second | Peak Temporal memory (MiB) "
        "| Peak Postgres disk (MiB) "
        "| First limit | Report | Spike S3b, other host |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for (_path, spec), (_, report) in zip(loaded, reports, strict=True):
        lines.append(f"{table_row(report, spec)} {spike_cell(spec)} |")
    lines += [platform_row(docs), "", FOOTNOTE, "", "## What the rows show", ""]
    lines += [f"- {finding}" for finding in FINDINGS]
    lines += ["", "## Rows not run", ""]
    skipped = [
        (spec, report)
        for (_, spec), (_, report) in zip(loaded, reports, strict=True)
        if report.rows[0].result == "not_run"
    ]
    for spec, report in skipped:
        lines.append(f"- {spec.variant}: {report.rows[0].reason}.")
    if not has_platform_report(docs):
        lines.append(f"- {PLATFORM_VARIANT}: {PLATFORM_REASON}.")
    lines += ["", "## Later experiments, not run", ""]
    lines += [f"- {name}: {why}." for name, why in LATER_EXPERIMENTS]
    lines += ["", "## Not worth varying", ""]
    lines += [f"- {name}: {why}." for name, why in NOT_WORTH_VARYING]
    lines += ["", "## Host", ""]
    lines += host_statement(docs, reports, yaml.safe_load(preset_file.read_text()))
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    docs = Path(argv[0]) if argv else DOCS
    try:
        text = render_table(docs)
    except MissingReport as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    (docs / TABLE).write_text(text)
    print(f"wrote {docs / TABLE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
