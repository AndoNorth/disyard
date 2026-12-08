"""The Markdown of a row's report and the row lines of the node-size table."""

from ..harness.driver import RowResult
from ..model import Report
from .rows import RowSpec
from .run import Outcome, stall_began_at


def _spike(spec: RowSpec) -> str:
    if spec.spike is None:
        return "spike S3b ran no such row"
    rate = f", {spec.spike.jobs_per_s} jobs/s" if spec.spike.jobs_per_s else ""
    return f"spike S3b (another host, another run): {spec.spike.outcome}{rate}"


def _max_series(result: RowResult) -> list[str]:
    """Each sample at which Temporal's `memory.events` `max` counter changed, with the jobs done."""
    lines, last = [], None
    for s in result.temporal_samples:
        if s.memory_max != last:
            lines.append(f"| {s.t:.0f} | {s.completed} | {s.memory_max} |")
            last = s.memory_max
    return lines


def render_report(outcome: Outcome) -> str:
    spec, report, result = outcome.spec, outcome.report, outcome.result
    row = report.rows[0]
    out = [f"# Node-size row: {spec.variant}", ""]
    out.append(f"- Result: **{row.result}**" + (f", {row.reason}" if row.reason else ""))
    if result is not None:
        out.append(
            f"- Jobs: {result.completed} of {result.jobs} completed, {result.failed} failed, "
            f"in {result.elapsed_s:.0f} s"
        )
        out.append(f"- Jobs per second: {row.jobs_per_s}")
        out.append(
            f"- Peak memory (anon): temporal {result.peak_memory_mib['temporal']:.0f} MiB, "
            f"postgres {result.peak_memory_mib['postgres']:.0f} MiB"
        )
        out.append(f"- Peak Postgres disk: {row.peak_disk_mib} MiB")
        if result.first_limit:
            began = stall_began_at(result)
            onset = (
                f"; `memory.events` `max` first rose at {began} jobs"
                if began is not None
                else "; `max` never rose"
            )
            out.append(
                f"- First limit: {result.first_limit.component} `{result.first_limit.signal}`, "
                f"detected at {result.first_limit.t:.0f} s with {result.completed} jobs done{onset}"
            )
        else:
            out.append("- First limit: none")
    low = outcome.min_available_mib
    if low is not None:
        out.append(f"- Host memory available during the row: lowest {low:.0f} MiB")
    out.append(f"- {_spike(spec)}")
    out.append(f"- Flags: {', '.join(report.flags) or 'none'}")
    if result is not None and result.first_limit and result.first_limit.signal == "memory_stall":
        out += [
            "",
            "## Temporal `memory.events` `max` series",
            "",
            "Each sample at which the counter changed.",
            "",
            "| t (s) | jobs completed | max |",
            "| --- | --- | --- |",
            *_max_series(result),
        ]
    out += ["", f"Report: `{report.header.run_id}.json`.", ""]
    return "\n".join(out)


def table_row(report: Report, spec: RowSpec) -> str:
    row = report.rows[0]
    limit = f"{row.first_limit.component} {row.first_limit.signal}" if row.first_limit else "none"
    fmt = lambda v: "n/a" if v is None else f"{v:,.0f}" if v >= 100 else f"{v}"  # noqa: E731
    result = row.result if not row.reason else f"{row.result}: {row.reason}"
    link = f"[{report.header.run_id}]({report.header.run_id}.md)"
    return (
        f"| {spec.variant} | {result} | {fmt(row.jobs_per_s)} | {fmt(row.peak_memory_mib)} | "
        f"{fmt(row.peak_disk_mib)} | {limit} | {link} |"
    )
