"""Loads one file of the load contract and checks it against the models.

Usage: python -m dsy_loadgen.contract --check FILE [--as NAME]
NAME is a key of models.FILES. Without it, the name is the directory under vectors/ that holds
the file, or else the file's stem, so scenario.yaml is checked as scenario. A ledger file holds
one line per JSON object.
Exit 0 valid, 1 invalid with "reason: <code>: <path>: <detail>" on stderr, 2 usage.
"""

import argparse
import json
import re
import sys
from pathlib import Path

import yaml
from pydantic import ValidationError

from .models import FILES, Scenario


class _Loader(yaml.SafeLoader):
    """YAML 1.2 booleans: only true and false, so a mode `off` stays the string it spells."""


_Loader.yaml_implicit_resolvers = {
    first: [(tag, pattern) for tag, pattern in resolvers if tag != "tag:yaml.org,2002:bool"]
    for first, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_Loader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(?:true|false)$"), "tf")


def load_document(text: str):
    """The document of a YAML or JSON scenario or output file."""
    return yaml.load(text, Loader=_Loader)  # noqa: S506 - a SafeLoader subclass


class Refused(Exception):
    def __init__(self, code: str, path: str, detail: str):
        super().__init__(f"{code}: {path}: {detail}")
        self.code = code


def _validate(name: str, document, line: str = "") -> None:
    try:
        FILES[name].model_validate(document)
    except ValidationError as error:
        first = error.errors()[0]
        parts = [line] if line else []
        parts += [str(part) for part in first["loc"]]
        raise Refused("schema-violation", ".".join(parts) or ".", first["msg"]) from None


def _duplicates(path: str, names: list[str]) -> None:
    seen: set[str] = set()
    for name in names:
        if name in seen:
            raise Refused("duplicate-name", path, f"{name} is listed twice")
        seen.add(name)


def check_scenario(document) -> None:
    _validate("scenario", document)
    scenario = Scenario.model_validate(document)
    _duplicates("shapes", [s.name for s in scenario.shapes])
    _duplicates("tenants", [t.name for t in scenario.tenants])
    _duplicates("points", [p.name for p in scenario.points])
    shapes = {s.name for s in scenario.shapes}
    for i, tenant in enumerate(scenario.tenants):
        if tenant.shape not in shapes:
            raise Refused(
                "unknown-shape", f"tenants.{i}.shape", f"{tenant.shape} is not in the shapes"
            )


def check_file(path: Path, name: str) -> None:
    try:
        text = path.read_text()
        if name == "ledger":
            lines = [(n, line) for n, line in enumerate(text.splitlines(), 1) if line.strip()]
            for n, line in lines:
                _validate("ledger", json.loads(line), f"line {n}")
            return
        document = load_document(text)
    except (UnicodeDecodeError, ValueError, yaml.YAMLError) as error:
        raise Refused("schema-violation", ".", f"not readable: {error}") from None
    if name == "scenario":
        check_scenario(document)
    else:
        _validate(name, document)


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
    parser = argparse.ArgumentParser(prog="dsy_loadgen.contract")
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
    try:
        check_file(args.check, name)
    except Refused as refusal:
        print(f"reason: {refusal}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
