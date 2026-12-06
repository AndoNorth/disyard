"""A stub raises the lane error for exactly the names of its module's STUBBED, and nothing else."""

import importlib
import inspect

import pytest

LANES = {"main": "W", "bundle": "W", "level1": "W", "fault": "W", "paced_sim": "G"}
MODULES = {name: importlib.import_module(f"dsy_workloads.{name}") for name in LANES}


@pytest.mark.parametrize("module", MODULES)
def test_every_stub_of_a_module_is_listed(module):
    """A public name defined in a module that raises the lane error must be in STUBBED."""
    stubbed = MODULES[module].STUBBED
    for name, obj in inspect.getmembers(MODULES[module]):
        if name.startswith("_") or getattr(obj, "__module__", None) != MODULES[module].__name__:
            continue
        if inspect.isfunction(obj) or inspect.isclass(obj):
            assert ("not_implemented(" in inspect.getsource(obj)) == (name in stubbed), name
