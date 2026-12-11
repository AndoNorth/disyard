"""The comparison of a report with the previous baseline of the same preset, node shape, load,
host class and point.

The delta is informational: nothing here fails a run for a slowdown.
"""

from ..model import Against, Comparison, Delta, Header, Load, Report


class ComparisonRefused(Exception):
    """The previous report is not one this report may be compared with."""


def node_shape(header: Header) -> list[tuple]:
    return sorted((n.role, n.count, n.cpus, n.memory_mib) for n in header.nodes)


def describe(load: Load) -> str:
    return f"{load.profile} ({load.mode}, {load.hash[:8]})"


def refusal(current: Report, previous: Report) -> str | None:
    """Why `previous` is not a valid comparison for `current`, or None."""
    here, there = current.header, previous.header
    if there.host_class != here.host_class:
        return (
            f"host class {there.host_class} of the previous report differs from "
            f"{here.host_class}: a number never crosses machines"
        )
    if there.preset != here.preset:
        return f"preset {there.preset} of the previous report differs from {here.preset}"
    if node_shape(there) != node_shape(here):
        return (
            "the node shape of the previous report differs from this report's: "
            "a number never crosses cluster sizes"
        )
    if there.load != here.load:
        return (
            f"load {describe(there.load)} of the previous report differs from {describe(here.load)}"
        )
    if there.point != here.point:
        return f"point {there.point} of the previous report differs from {here.point}"
    # A rehearsal's shortened timeouts make it a `rehearsal` kind, never a baseline.
    if previous.kind != "baseline":
        return f"the previous report is a {previous.kind} report, not a baseline"
    return None


def compare(current: Report, previous: Report) -> Comparison:
    """The change of each measurement's p50 from `previous`, in percent of the previous p50.

    A measurement missing from `previous`, or whose previous p50 is 0, has no delta."""
    if reason := refusal(current, previous):
        raise ComparisonRefused(reason)
    before = {m.name: m for m in previous.measurements}
    deltas = [
        Delta(name=m.name, delta_pct=round((m.p50 - old.p50) / old.p50 * 100, 2))
        for m in current.measurements
        if (old := before.get(m.name)) and old.p50 > 0
    ]
    there = previous.header
    return Comparison(
        against=Against(
            run_id=there.run_id,
            point=there.point,
            kind=previous.kind,
            preset=there.preset,
            host_class=there.host_class,
            nodes=there.nodes,
            load=there.load,
            rehearsal=there.rehearsal,
        ),
        deltas=deltas,
    )
