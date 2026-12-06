import pytest

LIVE = ("test_engine.py", "test_control.py")


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    """The folder above marks every test `failure`, which keeps it out of every tier. The tests of
    the scenario logic need no cluster and are not scenarios, so they take no marker: the hook of
    the folder above calls `add_marker` after this one, and these items ignore it."""
    for item in items:
        if "engines" in item.path.parts and item.path.name not in LIVE:
            item.add_marker = lambda *_args, **_kwargs: None
