"""The dated reports of a folder: the previous baseline of a report, and the writing of the pair.

"Previous" is the latest dated baseline of the same preset, point and host class that
`compare.refusal` accepts, whatever `baselines.md` accepts later.
"""

import json
from pathlib import Path

from ..model import Report
from .compare import compare, refusal
from .render import render, report_name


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
    target.write_text(json.dumps(report.to_json_data(), indent=2) + "\n")
    target.with_suffix(".md").write_text(render(report))
    return target
