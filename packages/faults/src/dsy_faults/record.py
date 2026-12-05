"""Writes the record of one scenario run: its verdict by the rule of the contract and the bound that
a catalogue entry derives from its inputs.

The sha, host and preset of a record come from the environment, so a run that does not say what it
ran on cannot write one.
"""

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from .bounds import REPO_ROOT, bound_s
from .contract import Refused, check_record
from .errors import FaultsError
from .scenario import Entry, Record

Outcome = Literal["pass", "fail", "not_reachable"]


class RecordError(FaultsError):
    """The run cannot be recorded: the environment or the invariants it answers are incomplete."""


def verdict_of(outcome: Outcome, invariants: Mapping[str, bool]) -> Outcome:
    """A broken invariant forces `fail`; a recovery over its bound never does."""
    if outcome == "fail" or False in invariants.values():
        return "fail"
    return outcome


def _env(environ: Mapping[str, str], name: str) -> str:
    value = environ.get(name, "")
    if not value:
        raise RecordError(
            f"{name} is not set, a record names the {name.removeprefix('DSY_')} it ran on"
        )
    return value


def build(
    entry: Entry,
    *,
    observed: list[str],
    outcome: Outcome,
    invariants: Mapping[str, bool],
    recovery_s: float | None,
    total_s: float,
    trace_url: str | None = None,
    dashboard_url: str | None = None,
    rehearsal: bool = False,
    environ: Mapping[str, str] = os.environ,
    root: Path = REPO_ROOT,
) -> Record:
    declared = set(entry.invariants)
    if set(invariants) != declared:
        raise RecordError(
            f"{entry.id} answers {sorted(invariants)}, its entry declares {sorted(declared)}"
        )
    value_s, inputs = bound_s(entry, root)
    preset = _env(environ, "DSY_PRESET")
    document = {
        "id": entry.id,
        "expected": entry.expected,
        "observed": observed,
        "verdict": verdict_of(outcome, invariants),
        "invariants": dict(invariants),
        "durations": {"recovery_s": recovery_s, "total_s": total_s},
        "bound": {
            "value_s": value_s,
            "inputs": {
                name: {"value": r.value, "estimate": r.estimate, "source": r.source}
                for name, r in inputs.items()
            },
            "over": recovery_s is not None and recovery_s > value_s,
        },
        "trace_url": trace_url,
        "dashboard_url": dashboard_url,
        "preset": preset,
        "host": _env(environ, "DSY_HOST"),
        "sha": _env(environ, "DSY_SHA"),
        "rehearsal": rehearsal,
    }
    try:
        check_record(document)
    except Refused as refusal:
        raise RecordError(f"{entry.id}: the record is refused, {refusal}") from None
    return Record.model_validate(document)


def path_in(run_dir: Path, scenario_id: str) -> Path:
    return run_dir / f"{scenario_id}.json"


def write(record: Record, run_dir: Path) -> Path:
    """One JSON file per scenario run, named by the scenario id."""
    run_dir.mkdir(parents=True, exist_ok=True)
    target = path_in(run_dir, record.id)
    target.write_text(json.dumps(record.model_dump(), indent=2) + "\n")
    return target


def read(path: Path) -> Record:
    return Record.model_validate_json(path.read_text())
