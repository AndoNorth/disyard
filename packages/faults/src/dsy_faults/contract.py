"""Loads one file of the scenario contract and checks it against the models and the rules of its
README.

Usage: python -m dsy_faults.contract --check FILE [--as NAME]
NAME is a key of scenario.FILES. Without it, the name is the directory under vectors/ that holds the
file, or else the file's stem. DSY_REPO_ROOT points the bound inputs at another tree, which the
tests use.
Exit 0 valid, 1 invalid with "reason: <code>: <path>: <detail>" on stderr, 2 usage.
"""

import argparse
import os
import sys
from pathlib import Path

import yaml
from pydantic import ValidationError

from .bounds import REPO_ROOT, BoundError, evaluate, formula_names, read_contract_input
from .scenario import DURATION, FILES, INVARIANTS, SCENARIOS, Catalogue, ContractInput, Record


class Refused(Exception):
    def __init__(self, code: str, path: str, detail: str):
        super().__init__(f"{code}: {path}: {detail}")
        self.code = code


def _is_duration(trigger) -> bool:
    if not isinstance(trigger, dict):
        return True
    state = trigger.get("state")
    return (isinstance(state, str) and DURATION.match(state) is not None) or any(
        key not in ("observe", "state") for key in trigger
    )


def _prechecks_catalogue(document) -> None:
    entries = document.get("entries") if isinstance(document, dict) else None
    for i, entry in enumerate(entries if isinstance(entries, list) else []):
        if not isinstance(entry, dict):
            continue
        at = f"entries.{i}"
        if "trigger" not in entry:
            raise Refused(
                "missing-trigger",
                f"{at}.trigger",
                "an entry fires on an observed state and names it",
            )
        if _is_duration(entry["trigger"]):
            raise Refused(
                "duration-trigger",
                f"{at}.trigger",
                "a trigger is an observed state, never a length of time",
            )
        if entry.get("scenario") not in SCENARIOS:
            raise Refused(
                "unknown-scenario",
                f"{at}.scenario",
                f"{entry.get('scenario')!r} is not one of the 27 scenarios",
            )
        for invariant in entry.get("invariants") or []:
            if invariant not in INVARIANTS:
                raise Refused(
                    "unknown-invariant",
                    f"{at}.invariants",
                    f"{invariant!r} is not an invariant of the contract",
                )


def check_catalogue(document, root: Path) -> None:
    _prechecks_catalogue(document)
    catalogue = _validate(Catalogue, document)
    seen: set[str] = set()
    for i, entry in enumerate(catalogue.entries):
        at = f"entries.{i}"
        if entry.id in seen:
            raise Refused("duplicate-id", f"{at}.id", f"{entry.id} is listed twice")
        seen.add(entry.id)
        try:
            names = formula_names(entry.bound.formula)
            if not names:
                raise Refused(
                    "bound-is-typed-number",
                    f"{at}.bound.formula",
                    "a formula names at least one input, so no bound is a typed number",
                )
            for name in sorted(names - entry.bound.inputs.keys()):
                raise Refused(
                    "formula-unknown-input",
                    f"{at}.bound.formula",
                    f"names {name}, which is not an input",
                )
            values = {}
            for name, item in entry.bound.inputs.items():
                values[name] = (
                    read_contract_input(item, root)
                    if isinstance(item, ContractInput)
                    else item.value
                )
            evaluate(entry.bound.formula, values)
        except BoundError as error:
            raise Refused(error.code, f"{at}.bound", error.detail) from None


def check_record(document) -> None:
    if isinstance(document, dict):
        invariants = document.get("invariants")
        if (
            document.get("verdict") == "pass"
            and isinstance(invariants, dict)
            and False in invariants.values()
        ):
            broken = sorted(k for k, v in invariants.items() if v is False)
            raise Refused(
                "invariant-false-on-pass",
                "verdict",
                f"a pass has no false invariant, {', '.join(broken)} is false",
            )
        bound = document.get("bound")
        if isinstance(bound, dict) and "value_s" in bound and not bound.get("inputs"):
            raise Refused(
                "bound-without-inputs",
                "bound.inputs",
                "a bound value carries the inputs that derived it",
            )
    record = _validate(Record, document)
    recovery = record.durations.recovery_s
    if recovery is not None and record.bound.over != (recovery > record.bound.value_s):
        raise Refused(
            "over-mismatch",
            "bound.over",
            f"recovery {recovery:g} s against a bound of {record.bound.value_s:g} s",
        )


def _validate(model, document):
    try:
        return model.model_validate(document)
    except ValidationError as error:
        first = error.errors()[0]
        raise Refused(
            "schema-violation", ".".join(str(p) for p in first["loc"]) or ".", first["msg"]
        ) from None


def check_file(path: Path, name: str, root: Path) -> None:
    try:
        document = yaml.safe_load(path.read_text())
    except (UnicodeDecodeError, yaml.YAMLError) as error:
        raise Refused("schema-violation", ".", f"not readable: {error}") from None
    if name == "catalogue":
        check_catalogue(document, root)
    else:
        check_record(document)


def name_of(path: Path, given: str | None) -> str | None:
    if given:
        return given
    parts = path.resolve().parts
    if "vectors" in parts:
        candidate = parts[parts.index("vectors") + 1]
        if candidate in FILES:
            return candidate
    return path.stem if path.stem in FILES else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dsy_faults.contract")
    parser.add_argument("--check", metavar="FILE", type=Path, required=True)
    parser.add_argument("--as", dest="name", choices=sorted(FILES))
    args = parser.parse_args(argv)
    if not args.check.is_file():
        print(f"usage: {args.check} is not a file", file=sys.stderr)
        return 2
    name = name_of(args.check, args.name)
    if name is None:
        print(f"usage: cannot tell which schema {args.check} is, pass --as NAME", file=sys.stderr)
        return 2
    root = Path(os.environ.get("DSY_REPO_ROOT", REPO_ROOT))
    try:
        check_file(args.check, name, root)
    except Refused as refusal:
        print(f"reason: {refusal}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
