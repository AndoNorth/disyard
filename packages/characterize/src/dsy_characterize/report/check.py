"""`scripts/check-characterization.sh`: every dated report under `docs/characterization/` passes
`contracts/baseline/check.sh`, is named for its header, and has the Markdown that its JSON renders.

Exit 0 every report holds, 1 a report fails (one `<file>: <reason>` line each), 2 usage or a
folder that does not exist. Every `*.json` but `soak-*.json` is a report.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

from pydantic import ValidationError

from ..model import Report
from .layout import WORKING_COPY
from .render import render, report_name

DOCS = WORKING_COPY / "docs/characterization"
LOADER = WORKING_COPY / "contracts/baseline/check.sh"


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
    if not failed:
        print(f"{len(reports)} report(s) checked")
    return 1 if failed else 0
