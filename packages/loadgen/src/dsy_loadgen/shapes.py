"""The job template that a shape builds, enough to check it under a limits profile and to read its
class hint."""

import hashlib
import json
import math

from dsy_jobcheck import validate as check_template
from dsy_plan import class_hint, compile_plan, stats

from .models import Shape

SIM_CPU = 0.25
SIM_MEMORY_MIB = 384
AGG_CPU = 1
AGG_MEMORY_MIB = 512
SIM_RETRIES = 1
LEVEL0_TIMEOUT_S = 60
AGG_TIMEOUT_S = 600
# The entry module of the workload library bundle, and one with no Run class.
REAL_ENTRY = "dsy_workloads.main"
NO_RUN_ENTRY = "app"
PARAMETER_TYPES = {bool: "boolean", int: "integer", str: "string"}
AGGREGATIONS = ("digest_list", "summary_stats")


def source_reference(name: str, variant: int = 0) -> dict:
    """A content-addressed reference of the bundle `name` at `variant`, for a check that resolves no
    bundle."""
    sha = hashlib.sha256(f"{name}:{variant}".encode()).hexdigest()
    return {
        "uri": f"s3://dsy-sources/sha256/{sha[:2]}/{sha}",
        "sha256": sha,
        "size": 1,
        "name": f"{name}.tar",
        "kind": "source",
    }


def parameter_type(value) -> str | None:
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return "string-list"
    return PARAMETER_TYPES.get(type(value))


def has_template(shape: Shape) -> bool:
    """An aggregate-only shape is a job over stored results, which has no per-job template."""
    return shape.aggregate != "aggregate_only"


def template(shape: Shape) -> dict:
    """The template of one job of `shape`: `chains` compile and simulate pairs and, with an
    aggregate, one aggregate task over every simulate result. The last `failing_chains` chains
    compile an entry that has no Run class."""
    run_timeout_s = (
        max(LEVEL0_TIMEOUT_S, math.ceil(shape.nominal_duration_s / SIM_CPU))
        if shape.nominal_duration_s and shape.level
        else LEVEL0_TIMEOUT_S
    )
    parameters = {"seed": "seed"}
    parameters.update({k: parameter_type(v) or "string" for k, v in shape.parameters.items()})
    args = {key: {"param": key} for key in shape.parameters}
    tasks: dict = {}
    for n in range(shape.chains):
        failing = n >= shape.chains - shape.failing_chains
        tasks[f"c{n}-build"] = {
            "type": "compile",
            "params": {
                "source": source_reference(shape.bundle.name),
                "entry": NO_RUN_ENTRY if failing else REAL_ENTRY,
            },
        }
        tasks[f"c{n}-sim"] = {
            "type": "simulate",
            "inputs": [{"task": f"c{n}-build", "output": "component"}],
            "cpu": SIM_CPU,
            "memory_mib": SIM_MEMORY_MIB,
            "run_timeout_s": run_timeout_s,
            "retries": SIM_RETRIES,
            "checkpoint": shape.checkpoint,
            "params": {
                "workload": shape.workload or "echo",
                "args": dict(args),
                "seed": {"param": "seed"},
            },
        }
    if shape.aggregate in AGGREGATIONS:
        tasks["agg"] = {
            "type": "aggregate",
            "inputs": [{"task": f"c{n}-sim", "output": "result"} for n in range(shape.chains)],
            "cpu": AGG_CPU,
            "memory_mib": AGG_MEMORY_MIB,
            "run_timeout_s": AGG_TIMEOUT_S,
            "allow_partial": shape.failing_chains > 0,
            "params": {"aggregation": shape.aggregate},
        }
    return {"schema": "urn:dsy:schema:job:1.0", "parameters": parameters, "tasks": tasks}


def check(shape: Shape, profile):
    """The report of `dsy_jobcheck.validate` over the template of `shape` under `profile`."""
    return check_template(json.dumps(template(shape)).encode(), profile)


def hint(report, profile) -> str:
    """The class (`short` or `long`) that the critical path bound of a valid template gives."""
    return class_hint(stats(compile_plan(report.document, profile), profile), profile)
