"""The `t1` fixture, the markers `pair` and `isolated` and the deselection of gated markers,
registered as a pytest plugin by the package entry point."""

import ast
import re

import pytest
from _pytest.mark.expression import Expression

from .session import REFUSED_EXIT, LockTimeout, Session

ISOLATED = "isolated"
# Markers whose tests run only when a marker expression names them.
GATED = (ISOLATED, "cluster", "slow")


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "pair: needs a store and a database in one session, which holds two containers"
    )
    config.addinivalue_line(
        "markers",
        f"{ISOLATED}: starts containers of its own, runs only under `-m {ISOLATED}` and holds at "
        "most two containers",
    )


def names(expression: str, marker: str) -> bool:
    """Whether a marker expression asks for `marker`, naming it outside any `not`."""
    if not expression.strip():
        return False
    # pytest's own compiler rejects a malformed expression with the error it always gives.
    Expression.compile(expression)
    # Each identifier becomes a call so Python's parser reads the and/or/not grammar pytest shares.
    tree = ast.parse(re.sub(r"[^\s()]+", _quote, expression), mode="eval")

    def positive(node: ast.AST, asked: bool) -> bool:
        if isinstance(node, ast.Call):
            return asked and node.args[0].value == marker
        if isinstance(node, ast.UnaryOp):
            return positive(node.operand, not asked)
        return any(positive(child, asked) for child in ast.iter_child_nodes(node))

    return positive(tree.body, True)


def _quote(match: re.Match) -> str:
    word = match.group()
    return word if word in {"and", "or", "not"} else f"_({word!r})"


def pytest_collection_modifyitems(config, items):
    """Deselects every test of a gated marker unless the marker expression asks for that marker."""
    expression = config.option.markexpr or ""
    kept, deselected = [], []
    for item in items:
        gated = [m for m in GATED if item.get_closest_marker(m)]
        (deselected if any(not names(expression, m) for m in gated) else kept).append(item)
    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = kept


@pytest.fixture(scope="session")
def t1(request):
    """A T1 session. A missing Docker fails the test and is never a skip.

    It holds two containers when any collected test carries the marker `pair`, and one otherwise.
    A lock wait that runs out ends the run with exit 4 and a `refused:` message, not a test failure.
    """
    paired = any(item.get_closest_marker("pair") for item in request.session.items)
    session = Session(containers=2 if paired else 1)
    try:
        session.__enter__()
    except LockTimeout as exc:
        pytest.exit(str(exc), returncode=REFUSED_EXIT)
    try:
        yield session
    finally:
        session.close()
