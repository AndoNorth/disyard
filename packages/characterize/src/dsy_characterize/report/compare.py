"""The comparison of a report with the previous baseline of the same preset, host class and point.

The delta is informational: nothing here fails a run for a slowdown.
"""

from ..model import Against, Comparison, Delta, Report


class ComparisonRefused(Exception):
    """The previous report is not one this report may be compared with."""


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
    if there.point != here.point:
        return f"point {there.point} of the previous report differs from {here.point}"
    if previous.kind == "rehearsal" or there.rehearsal:
        return "the previous report is a rehearsal, whose shortened timeouts are no baseline"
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
            rehearsal=there.rehearsal,
        ),
        deltas=deltas,
    )
