"""Derives a recovery bound from a catalogue entry: no bound is a typed number.

An entry holds a formula over named inputs. A contract input is read from its contract file when the
bound is needed, and an estimate input is a literal that the record flags `estimate`.
"""

import ast
import operator
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from .scenario import ContractInput, Entry

REPO_ROOT = Path(__file__).resolve().parents[4]
_STEP = re.compile(r"^(?P<name>[A-Za-z0-9_]+)(\[(?P<field>[A-Za-z0-9_]+)=(?P<value>[^\]]+)\])?$")
_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}


class BoundError(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class Resolved:
    value: float
    estimate: bool
    source: str


def read_key(document, key: str):
    """The value at a dotted key. A step `name[field=value]` picks the list item whose field equals
    value."""
    node = document
    for step in key.split("."):
        found = _STEP.match(step)
        if found is None:
            raise BoundError("unknown-contract-key", f"{key}: bad step {step!r}")
        if not isinstance(node, dict) or found["name"] not in node:
            raise BoundError("unknown-contract-key", f"{key}: no {found['name']!r}")
        node = node[found["name"]]
        if found["field"]:
            matches = [
                i
                for i in node
                if isinstance(i, dict) and str(i.get(found["field"])) == found["value"]
            ]
            if len(matches) != 1:
                raise BoundError(
                    "unknown-contract-key", f"{key}: {len(matches)} items match {step!r}"
                )
            node = matches[0]
    return node


def read_contract_input(item: ContractInput, root: Path) -> float:
    path = root / item.path
    if not path.is_file():
        raise BoundError("unknown-contract-key", f"{item.path} is not a file")
    value = read_key(yaml.safe_load(path.read_text()), item.key)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise BoundError("unknown-contract-key", f"{item.path} {item.key} is not a number")
    return float(value)


def formula_names(formula: str) -> set[str]:
    return {n.id for n in ast.walk(_parse(formula)) if isinstance(n, ast.Name)}


def _parse(formula: str) -> ast.expr:
    try:
        tree = ast.parse(formula, mode="eval").body
    except SyntaxError:
        raise BoundError("bad-formula", f"{formula!r} is not an arithmetic expression") from None
    for node in ast.walk(tree):
        if not isinstance(
            node,
            ast.BinOp
            | ast.UnaryOp
            | ast.Constant
            | ast.Name
            | ast.Add
            | ast.Sub
            | ast.Mult
            | ast.Div
            | ast.USub
            | ast.expr_context,
        ):
            raise BoundError(
                "bad-formula",
                f"{formula!r} uses {type(node).__name__}, only + - * / and parentheses are allowed",
            )
        if isinstance(node, ast.Constant) and (
            isinstance(node.value, bool) or not isinstance(node.value, int | float)
        ):
            raise BoundError("bad-formula", f"{formula!r} holds a constant that is not a number")
    return tree


def evaluate(formula: str, values: dict[str, float]) -> float:
    def walk(node):
        if isinstance(node, ast.Constant):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise BoundError(
                    "formula-unknown-input", f"{formula!r} names {node.id}, which is not an input"
                )
            return values[node.id]
        if isinstance(node, ast.UnaryOp):
            return -walk(node.operand)
        return _OPERATORS[type(node.op)](walk(node.left), walk(node.right))

    return walk(_parse(formula))


def resolve(entry: Entry, root: Path = REPO_ROOT) -> dict[str, Resolved]:
    """Every input of the entry's bound, contract keys read from their files."""
    resolved = {}
    for name, item in entry.bound.inputs.items():
        if isinstance(item, ContractInput):
            resolved[name] = Resolved(
                read_contract_input(item, root), False, f"{item.path} {item.key}"
            )
        else:
            resolved[name] = Resolved(item.value, True, item.source)
    return resolved


def bound_s(entry: Entry, root: Path = REPO_ROOT) -> tuple[float, dict[str, Resolved]]:
    inputs = resolve(entry, root)
    return evaluate(entry.bound.formula, {name: r.value for name, r in inputs.items()}), inputs
