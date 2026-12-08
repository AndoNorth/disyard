"""`just characterize render <report.json>` and `just characterize check`."""

import json
import sys
from pathlib import Path

from ..model import Report
from .check import main as check_main
from .render import render


def main(argv: list[str]) -> int:
    if argv[:1] == ["check"]:
        return check_main(argv[1:])
    if argv[:1] == ["render"] and len(argv) == 2:
        source = Path(argv[1])
        report = Report.model_validate(json.loads(source.read_text()))
        target = source.with_suffix(".md")
        target.write_text(render(report))
        print(f"wrote {target}")
        return 0
    print("usage: characterize render <report.json> | check [<folder>]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
