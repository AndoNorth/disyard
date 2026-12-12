"""`scripts/check-characterization.sh`: every dated report under `docs/characterization/` passes
`contracts/baseline/check.sh`, is named for its header, and has the Markdown that its JSON renders,
and every row of `baselines.md` names committed baselines of its own preset and host class.

Exit 0 every report and row holds, 1 one fails (one `<file>: <reason>` line each), 2 usage or a
folder that does not exist. Every `*.json` but `soak-*.json` is a report.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from pydantic import ValidationError

from ..model import Report
from ..soak.runner import has_accepted_baseline
from .layout import WORKING_COPY
from .render import render, report_name

DOCS = WORKING_COPY / "docs/characterization"
LOADER = WORKING_COPY / "contracts/baseline/check.sh"
BASELINES = "baselines.md"
LINK = re.compile(r"\]\(([^)]+)\)")


def problems(json_path: Path, loader: Path = LOADER) -> list[str]:
    """What is wrong with one committed report; empty when it holds."""
    done = subprocess.run(
        [shutil.which("bash"), str(loader), str(json_path), "--as", "report"],
        capture_output=True,
        text=True,
    )
    if done.returncode != 0:
        return [done.stderr.strip() or f"the baseline loader exited {done.returncode}"]
    report = Report.model_validate(json.loads(json_path.read_text()))
    found = []
    if json_path.stem != report_name(report):
        found.append(f"named {json_path.stem}, its header names it {report_name(report)}")
    markdown = json_path.with_suffix(".md")
    if not markdown.is_file():
        found.append(f"{markdown.name} is missing: `just characterize render {_shown(json_path)}`")
    elif markdown.read_text() != render(report):
        found.append(
            f"{markdown.name} is not the render of {json_path.name}: "
            "it was edited by hand or the report changed; render it again"
        )
    return found


def baseline_rows(text: str) -> list[list[str]]:
    """The cells of each row of the table in `baselines.md`, below its header and separator."""
    table = [line.strip() for line in text.splitlines() if line.lstrip().startswith("|")]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in table[2:]]


def baseline_problems(path: Path) -> list[str]:
    """What is wrong with the rows of `baselines.md`; empty when every row holds.

    `just soak run` starts only on a row for its preset and host class, so each row must be one it
    reads, the only row of its pair, and link committed baseline reports of that preset and host
    class."""
    found: list[str] = []
    seen: set[tuple[str, str]] = set()
    for cells in baseline_rows(path.read_text()):
        if len(cells) < 3:
            found.append(f"row `{' | '.join(cells)}` has no reports cell")
            continue
        preset, host, linked = cells[0], cells[1], LINK.findall(cells[2])
        label = f"row {preset} {host}"
        if (preset, host) in seen:
            found.append(f"{label}: a second row for this preset and host class")
        seen.add((preset, host))
        if not has_accepted_baseline(preset, host, path):
            found.append(f"{label}: `just soak run` does not read it as the row of {preset}")
        if not linked:
            found.append(f"{label}: links no report")
        for name in linked:
            report_path = (path.parent / name).with_suffix(".json")
            if not report_path.is_file():
                found.append(f"{label}: {report_path.name} is not a committed report")
                continue
            report = Report.model_validate(json.loads(report_path.read_text()))
            h = report.header
            if (h.preset, h.host_class) != (preset, host):
                found.append(f"{label}: {report_path.name} measured {h.preset} on {h.host_class}")
            if report.kind != "baseline":
                found.append(f"{label}: {report_path.name} is a {report.kind} report")
    return found


def _shown(path: Path) -> str:
    """The path as the repository root, where `just characterize` runs, finds it."""
    resolved = path.resolve()
    return (
        str(resolved.relative_to(WORKING_COPY))
        if WORKING_COPY in resolved.parents
        else str(resolved)
    )


def main(argv: list[str]) -> int:
    if len(argv) > 1:
        print("usage: check-characterization.sh [<folder>]", file=sys.stderr)
        return 2
    folder = Path(argv[0]) if argv else DOCS
    if not folder.is_dir():
        print(f"usage: {folder} is not a folder", file=sys.stderr)
        return 2
    # The soak results are not reports; every other JSON is, so a misnamed one fails the name check.
    reports = sorted(p for p in folder.glob("*.json") if not p.name.startswith("soak-"))
    failed = False
    for path in reports:
        try:
            found = problems(path)
        except (ValidationError, ValueError) as error:
            found = [f"not readable as a report: {str(error).splitlines()[0]}"]
        for line in found:
            failed = True
            print(f"{path.name}: {line}", file=sys.stderr)
        if not found:
            print(f"ok {path.name}")
    table = folder / BASELINES
    if table.is_file():
        found = baseline_problems(table)
        for line in found:
            failed = True
            print(f"{table.name}: {line}", file=sys.stderr)
        if not found:
            print(f"ok {table.name}")
    if not failed:
        print(f"{len(reports)} report(s) checked")
    return 1 if failed else 0
