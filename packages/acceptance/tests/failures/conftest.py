"""The failure scenarios of the catalogue inject faults into the running cluster, so they run only
under the cluster lock, which `just failures` takes and announces in `DSY_CLUSTER_LOCK_HELD`. A
pytest run without that variable, such as a plain run over the package, skips each one before it
starts. The other tests of this folder read recorded runs or start containers of their own, and
run either way."""

import os
from pathlib import Path

import pytest
from dsy_faults.bounds import REPO_ROOT
from dsy_faults.docker import LOCK_ENV
from dsy_faults.runner import catalogue

HERE = Path(__file__).parent

# The catalogue id of each test `just failures` runs, by the test's file and function name.
LIVE = {
    (REPO_ROOT / file, name): entry.id
    for entry in catalogue()
    for file, name in [entry.test.split("::")]
}


def pytest_collection_modifyitems(items):
    """Every test under this folder carries `failure`, so no tier runs a scenario that was not asked
    for by name. A `*_logic.py` module holds the rules of the scenarios checked against recorded
    runs and stand-ins, needs no cluster, and stays in the unit tier."""
    for item in items:
        if HERE in Path(item.fspath).parents and not item.path.name.endswith("_logic.py"):
            item.add_marker(pytest.mark.failure)


# tryfirst, so the skip comes before any fixture of the scenario is set up.
@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    scenario = LIVE.get((item.path.resolve(), getattr(item, "originalname", item.name)))
    if scenario and not os.environ.get(LOCK_ENV):
        pytest.skip(f"needs the cluster lock, run `just failures -k {scenario}`")
