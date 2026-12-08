"""The dated reports of a folder: the previous baseline of a report, and the writing of the pair.

"Previous" is the latest dated baseline of the same preset, point and host class that
`compare.refusal` accepts, whatever `baselines.md` accepts later.
"""

import json
from pathlib import Path

from ..model import Report
from .compare import compare, refusal
from .render import render, report_name


class ReportExists(Exception):
    """The dated name is taken by a report of another run."""


def previous_baseline(folder: Path, current: Report) -> Report | None:
    found = []
    for path in sorted(folder.glob("*.json")):
        if path.name.startswith("soak-"):
            continue
        report = Report.model_validate(json.loads(path.read_text()))
        if report.header.run_id != current.header.run_id and not refusal(current, report):
            found.append((report.header.date, path.name, report))
    return max(found, key=lambda f: f[:2])[2] if found else None


def write_report(folder: Path, report: Report) -> Path:
    """Compares `report` with its previous baseline in `folder`, then writes the `.json` and the
    `.md` that renders it under the dated name. Returns the JSON path."""
    previous = previous_baseline(folder, report)
    report = report.model_copy(
        update={"comparison": compare(report, previous) if previous else None}
    )
    target = folder / f"{report_name(report)}.json"
    # A committed report is never edited, and a rerun of a point on the same day at the same commit
    # has the same name.
    if target.exists():
        held = json.loads(target.read_text())["header"]["run_id"]
        if held != report.header.run_id:
            raise ReportExists(
                f"{target.name} already holds run {held}, not {report.header.run_id}"
            )
    target.write_text(json.dumps(report.to_json_data(), indent=2) + "\n")
    target.with_suffix(".md").write_text(render(report))
    return target
