"""Reads a scenario file into the models and finds the faults that need no platform library: the
shape of the file, repeated names and a tenant that names a shape the scenario lacks."""

from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import ValidationError

from .contract import load_document
from .models import Scenario

# The most jobs a scenario may have and still read results back (decision Q1).
VERIFY_MAX_JOBS = 2_000


@dataclass(frozen=True)
class Finding:
    """One line of `validate`: a fault (`reason`) or a note that does not fail the file."""

    code: str
    path: str
    detail: str
    warning: bool = False

    def line(self) -> str:
        return f"{'warning' if self.warning else 'reason'}: {self.code}: {self.path}: {self.detail}"


def read(path: Path):
    """The document of a YAML or JSON scenario file, or a Finding when the file cannot be read."""
    try:
        return load_document(Path(path).read_text())
    except (UnicodeDecodeError, ValueError, yaml.YAMLError) as error:
        return Finding("schema-violation", ".", f"not readable: {error}")


def _dotted(location) -> str:
    return ".".join(str(part) for part in location) or "."


def _repeats(path: str, names: list[str]) -> list[Finding]:
    seen: set[str] = set()
    found = []
    for i, name in enumerate(names):
        if name in seen:
            found.append(Finding("duplicate-name", f"{path}.{i}.name", f"{name} is listed twice"))
        seen.add(name)
    return found


def parse(document) -> tuple[Scenario | None, list[Finding]]:
    """The scenario of a document, or None with every schema fault. A scenario that parses can
    still carry duplicate-name and unknown-shape findings."""
    if isinstance(document, Finding):
        return None, [document]
    try:
        scenario = Scenario.model_validate(document)
    except ValidationError as error:
        return None, [
            Finding("schema-violation", _dotted(e["loc"]), e["msg"]) for e in error.errors()
        ]
    found = [
        *_repeats("shapes", [s.name for s in scenario.shapes]),
        *_repeats("tenants", [t.name for t in scenario.tenants]),
        *_repeats("points", [p.name for p in scenario.points]),
    ]
    shapes = {s.name for s in scenario.shapes}
    found += [
        Finding("unknown-shape", f"tenants.{i}.shape", f"{t.shape} is not in the shapes")
        for i, t in enumerate(scenario.tenants)
        if t.shape not in shapes
    ]
    return scenario, found
