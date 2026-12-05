"""The fixtures of the workflow tests, which the segment tests on the harness's pool fake use."""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "workflow_tests_conftest", Path(__file__).parents[1] / "workflow" / "conftest.py"
)
_fixtures = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_fixtures)

accepted = _fixtures.accepted
plan = _fixtures.plan
rig = _fixtures.rig
