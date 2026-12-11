"""The evidence of a soak run and the result written from it.

A criterion reads one slice of the evidence, keyed `C1` to `C15`. Where the slice comes from is an
`EvidenceSource`, so the runner's loop, the result and the offline recompute of `just soak export`
run against recorded evidence with no cluster.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from string import Template
from typing import Protocol

from .criteria import bounds
from .criteria.c01_c08 import CRITERIA as FIRST
from .criteria.c01_c08 import Outcome
from .criteria.c09_c15 import CRITERIA as SECOND

SOAK_SCHEMA = "urn:dsy:schema:baseline:soak:1.0"
CRITERIA = {**FIRST, **SECOND}
EVIDENCE_FILE = "evidence.json"
TEMPLATE = Path(__file__).resolve().parents[5] / "docs/characterization/templates/soak-results.md"


class EvidenceSource(Protocol):
    def collect(self) -> dict[str, dict]:
        """The evidence of every criterion it can read, by criterion id. A criterion it cannot read
        is absent, and the result records it as an abort."""


class FileSource:
    """Evidence written by an earlier collection, `evidence.json` of a run folder."""

    def __init__(self, folder: Path):
        self.path = folder / EVIDENCE_FILE

    def collect(self) -> dict[str, dict]:
        return json.loads(self.path.read_text()) if self.path.exists() else {}


def write_evidence(folder: Path, evidence: Mapping[str, dict]) -> Path:
    path = folder / EVIDENCE_FILE
    path.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
    return path


@dataclass(frozen=True)
class Header:
    run_id: str
    day: date
    git_sha: str
    preset: str
    host_class: str
    rehearsal: bool
    duration_s: int

    def as_document(self) -> dict:
        return {
            "run_id": self.run_id,
            "date": self.day.isoformat(),
            "git_sha": self.git_sha,
            "preset": self.preset,
            "host_class": self.host_class,
            "rehearsal": self.rehearsal,
            "duration_s": self.duration_s,
        }


def compute(evidence: Mapping[str, dict]) -> tuple[dict[str, Outcome | None], list[str]]:
    """The outcome of each criterion, and a line for each one that could not be computed.

    A missing slice or one the criterion cannot read is an infrastructure gap, so the criterion
    has no outcome and the result records it as an abort.
    """
    outcomes: dict[str, Outcome | None] = {}
    gaps: list[str] = []
    for name, criterion in CRITERIA.items():
        if name not in evidence:
            outcomes[name] = None
            gaps.append(f"{name}: no evidence was collected")
            continue
        try:
            outcomes[name] = criterion(evidence[name])
        except (KeyError, TypeError, ValueError, IndexError) as error:
            outcomes[name] = None
            gaps.append(f"{name}: evidence unreadable ({type(error).__name__}: {error})")
    return outcomes, gaps


def _sort_key(name: str) -> int:
    return int(name[1:])


def result_document(
    header: Header,
    outcomes: Mapping[str, Outcome | None],
    abort_evidence: list[str],
    explained: bool,
) -> dict:
    """A soak result for `contracts/baseline/check.sh --as soak`.

    `explained` says an infrastructure abort or a preflight finding lies in the run: a failed
    criterion is then `explained`, and otherwise a `defect`. A criterion with no outcome is an
    `abort`, which needs the run's abort cause, so its gap joins the evidence.
    """
    table = bounds.table()
    criteria = {}
    for name in sorted(outcomes, key=_sort_key):
        outcome = outcomes[name]
        direction, limit = table[name]
        entry = {"direction": direction, "bound": limit}
        if outcome is None:
            entry |= {"verdict": "abort", "value": None, "source": "no evidence", "triage": "none"}
        else:
            entry |= {
                "verdict": outcome.verdict,
                "value": outcome.value,
                "source": outcome.source,
                "triage": ("explained" if explained else "defect")
                if outcome.verdict == "fail"
                else "none",
            }
        criteria[name] = entry
    return {
        "schema": SOAK_SCHEMA,
        "header": header.as_document(),
        "criteria": criteria,
        "abort": {
            "cause": "infrastructure" if abort_evidence else "none",
            "evidence": abort_evidence,
        },
    }


def verdicts(document: Mapping) -> dict[str, str]:
    return {name: c["verdict"] for name, c in document["criteria"].items()}


def render(document: Mapping, timetable: Mapping, notes: list[str]) -> str:
    """The write-up of a result, from the template."""
    rows = [
        f"| {name} | {c['verdict']} | {c['value']} | {c['direction']} {c['bound']} | "
        f"{c['source']} | {c['triage']} |"
        for name, c in document["criteria"].items()
    ]
    entries = [
        f"| {e['at_s']} | {e['ends_at_s']} | {e['scenario']} | {e['seed']} |"
        for e in timetable["entries"]
    ]
    abort = document["abort"]
    header = document["header"]
    return Template(TEMPLATE.read_text()).substitute(
        run_id=header["run_id"],
        date=header["date"],
        git_sha=header["git_sha"],
        preset=header["preset"],
        host_class=header["host_class"],
        rehearsal=str(header["rehearsal"]).lower(),
        duration_s=header["duration_s"],
        criteria="\n".join(rows),
        timetable="\n".join(entries) or "| none | | | |",
        abort_cause=abort["cause"],
        abort_evidence="\n".join(f"- {line}" for line in abort["evidence"]) or "- none",
        notes="\n".join(f"- {line}" for line in notes) or "- none",
    )
