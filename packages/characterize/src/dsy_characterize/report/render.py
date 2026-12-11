"""The Markdown of a report, and the file name of a dated report.

The Markdown is a pure function of the report JSON, so a committed `.md` that differs from the
render of its `.json` was edited by hand.
"""

from ..model import Measurement, Node, Report, Row


def report_name(report: Report) -> str:
    """`<date>-<preset>-<point>-<git sha>`, the sha cut to the 8 characters of a run id."""
    h = report.header
    return f"{h.date}-{h.preset}-{h.point}-{h.git_sha[:8]}"


def number(value: float) -> str:
    return f"{value:.6f}".rstrip("0").rstrip(".")


def cell(text: str) -> str:
    """Table cell text: a `|` (a PromQL regex matcher has one) or a newline would split the row."""
    return " ".join(text.split("\n")).replace("|", "\\|")


def signed(value: float) -> str:
    return f"{'+' if value > 0 else ''}{number(value)}%"


def _nodes(nodes: list[Node]) -> str:
    return (
        "; ".join(f"{n.role} {n.count} x {number(n.cpus)} CPUs, {n.memory_mib} MiB" for n in nodes)
        or "none"
    )


def render(report: Report) -> str:
    h = report.header
    flags = ", ".join(f"`{f}`" for f in report.flags) or "none"
    lines = [
        f"# {h.point} on {h.preset}, {h.host_class}, {h.date}",
        "",
        f"Kind: **{report.kind}**. Flags: {flags}.",
        "",
        "## Header",
        "",
        "| Field | Value |",
        "| --- | --- |",
        f"| run | `{h.run_id}` |",
        f"| git sha | `{h.git_sha}` |",
        f"| versions hash | `{h.versions_hash}` |",
        f"| preset | {h.preset}"
        + (f", file `{h.preset_hash}`" if h.preset_hash else ", no preset file")
        + " |",
        f"| nodes | {_nodes(h.nodes)} |",
        f"| load | {h.load.profile}, {h.load.mode}, `{h.load.hash}` |",
        f"| host class | {h.host_class} |",
        f"| host | {h.host.cpu_model}, {h.host.cores} cores, {h.host.ram_mib} MiB, "
        f"kernel {h.host.kernel}, WSL {'yes' if h.host.wsl else 'no'} |",
        f"| allocatable | {h.allocatable.cpu_millis} millicores, {h.allocatable.memory_mib} MiB |",
        f"| slots | {_counts(h.config.slots)} |",
        f"| caps | {_counts(h.config.caps)} |",
        f"| quotas | {_counts(h.config.quotas)} |",
        f"| heartbeat | {number(h.config.heartbeat_s)} s |",
        f"| checkpoint interval | {number(h.config.checkpoint_interval_s)} s |",
        f"| scenario | `{h.scenario.hash}`, seeds {', '.join(map(str, h.scenario.seeds))} |",
        f"| cache state | {h.cache_state} |",
        f"| quiet check | {'passed' if h.quiet_check.passed else 'failed'}"
        + "".join(f"; {cell(f)}" for f in h.quiet_check.findings)
        + " |",
        f"| rehearsal | {'yes' if h.rehearsal else 'no'} |",
        "",
        "## Measurements",
        "",
        "| Measurement | Unit | n | p50 | p90 | p99 | max | Query |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
        *(_measurement(m) for m in report.measurements),
        "",
        "## Repeats",
        "",
        f"{report.repeats.runs} run(s), median run {report.repeats.median_run}, spread "
        f"{number(report.repeats.spread_pct)}%{', noisy' if report.repeats.noisy else ''}.",
        "",
        "## Comparison",
        "",
    ]
    if report.comparison:
        c = report.comparison
        lines += [
            f"Against `{c.against.run_id}` ({c.against.preset}, {c.against.host_class}); "
            "p50 change, informational.",
            "",
            "| Measurement | Change |",
            "| --- | --- |",
            *(f"| {d.name} | {signed(d.delta_pct)} |" for d in c.deltas),
        ]
    else:
        lines.append("No previous baseline of this preset and host class.")
    if report.rows:
        lines += [
            "",
            "## Node-size rows",
            "",
            "| Variant | Result | Jobs/s | Peak memory MiB | Peak disk MiB | First limit "
            "| Reason |",
            "| --- | --- | --- | --- | --- | --- | --- |",
            *(_row(r) for r in report.rows),
        ]
    i = report.invariants
    lines += [
        "",
        "## Invariants",
        "",
        f"No job lost: {_yes(i.no_job_lost)}. No job doubled: {_yes(i.no_job_doubled)}. "
        f"Caps hold: {_yes(i.caps_hold)}.",
        "",
    ]
    return "\n".join(lines)


def _yes(held: bool) -> str:
    return "yes" if held else "**no**"


def _counts(counts: dict[str, int]) -> str:
    return ", ".join(f"{k} {v}" for k, v in counts.items())


def _measurement(m: Measurement) -> str:
    cells = [number(v) for v in (m.p50, m.p90, m.p99, m.max)]
    return f"| {m.name} | {m.unit} | {m.n} | {' | '.join(cells)} | `{cell(m.query)}` |"


def _row(r: Row) -> str:
    def figure(v: float | None) -> str:
        return "-" if v is None else number(v)

    limit = cell(f"{r.first_limit.component}: {r.first_limit.signal}") if r.first_limit else "-"
    return (
        f"| {cell(r.variant)} | {r.result} | {figure(r.jobs_per_s)} | {figure(r.peak_memory_mib)} "
        f"| {figure(r.peak_disk_mib)} | {limit} | {cell(r.reason) if r.reason else '-'} |"
    )
