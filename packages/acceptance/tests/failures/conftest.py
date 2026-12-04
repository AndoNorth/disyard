from pathlib import Path

import pytest

HERE = Path(__file__).parent


def pytest_collection_modifyitems(items):
    """Every test under this folder carries `failure`, so no tier runs a scenario that was not asked
    for by name."""
    for item in items:
        if HERE in Path(item.fspath).parents:
            item.add_marker(pytest.mark.failure)
