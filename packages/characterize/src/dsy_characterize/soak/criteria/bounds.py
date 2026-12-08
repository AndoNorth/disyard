"""The bound and direction of each criterion, read from the table of contracts/baseline/README.md so
that no bound is typed in the code that checks it."""

import re
from functools import cache
from pathlib import Path

README = Path(__file__).resolve().parents[6] / "contracts/baseline/README.md"
ROW = re.compile(r"^\| (C\d+) \|.*\| (max|min) \| ([\d.]+) \| [^|]+ \|[^|]+\|$", re.M)


@cache
def table() -> dict[str, tuple[str, float]]:
    """Criterion id to its direction and bound."""
    rows = {m[1]: (m[2], float(m[3])) for m in ROW.finditer(README.read_text())}
    if len(rows) != 15:
        raise ValueError(f"{README} holds {len(rows)} criteria rows, expected 15")
    return rows


def bound(criterion: str) -> float:
    return table()[criterion][1]
