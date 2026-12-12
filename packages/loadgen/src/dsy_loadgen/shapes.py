"""The job template that a shape builds, enough to check it under a limits profile and to read its
class hint."""

import hashlib
import json
import math
import tempfile
from functools import cache
from pathlib import Path

from dsy_jobcheck import validate as check_template
from dsy_kernel.expected import expected_digest
from dsy_kernel.summary import expected_summary
from dsy_keys import compile_cache_key
from dsy_plan import class_hint, compile_plan, stats
from dsy_runtime.calibrate import load as load_catalogue
from dsy_workloads import bundle as workload_bundle

from .models import SEED_MAX, Shape

SIM_CPU = 0.25
SIM_MEMORY_MIB = 384
AGG_CPU = 0.25
AGG_MEMORY_MIB = 512
SIM_RETRIES = 1
LEVEL0_TIMEOUT_S = 60
AGG_TIMEOUT_S = 600
# The entry module of the workload library bundle, and one with no Run class. Every bundle holds the
# second, so the submit check finds the entry and the compile task is the one that refuses it.
REAL_ENTRY = "dsy_workloads.main"
NO_RUN_ENTRY = "app"
NO_RUN_SOURCE = b"VALUE = 1\n"
PARAMETER_TYPES = {bool: "boolean", int: "integer", str: "string"}
AGGREGATIONS = ("digest_list", "summary_stats")


DEFAULT_UNITS = 100
HELD_MIB = 256
HEARTBEATS = 20
# A paced_sim task covers PACE simulated seconds per real second at DUTY_PCT percent of a core, so
# its real duration is nominal_duration_s whatever the CPU of the pod, and many share a slot.
PACE = 10
DUTY_PCT = 2
# A paced_sim task's run timeout is this multiple of its real duration. Dividing by the CPU, as for
# the other workloads, would give a 60 h soak task 10 days, above the 7-day job bound.
PACED_RUN_SLACK = 2


def seed_of(scenario_seed: int, n: int) -> int:
    """The seed of job `n`, a pure function of the scenario seed and the job number."""
    digest = hashlib.sha256(f"{scenario_seed}:{n}".encode()).digest()
    return int.from_bytes(digest[:8], "big") & SEED_MAX


def units_for(nominal_duration_s: float, cpu: float = SIM_CPU) -> int:
    """The work units that take `nominal_duration_s` in a pod of `cpu` cores, from the rate of the
    calibration catalogue, which is measured on one whole core."""
    return max(1, round(nominal_duration_s * load_catalogue()["units_per_second"] * cpu))


def workload_args(shape: Shape) -> dict:
    """The fixed arguments of the simulate task of `shape`: the step count of its workload, taken
    from `nominal_duration_s` when it is set, and a heartbeat about 20 times a run."""
    if not shape.level:
        return {}
    if shape.workload == "paced_sim":
        real_s = round(shape.nominal_duration_s or DEFAULT_UNITS)
        return {
            "sim_seconds": real_s * PACE,
            "pace": PACE,
            "duty_pct": DUTY_PCT,
            "heartbeat_every": max(1, real_s // HEARTBEATS),
        }
    steps = units_for(shape.nominal_duration_s) if shape.nominal_duration_s else DEFAULT_UNITS
    args = {"heartbeat_every": max(1, steps // HEARTBEATS)}
    if shape.workload == "io_churn":
        return {**args, "rows": steps, "row_bytes": 256}
    args["units"] = steps
    if shape.workload == "mem_hold":
        args["mib"] = HELD_MIB
    return args


def bundle_bytes(variant: str | None) -> bytes:
    """The workload library bundle of `variant` with the module of NO_RUN_ENTRY added. It declares
    the checkpoint formats the library reads and writes, because a module that declares none
    reads none, and the resume of a checkpointed task would be refused as unreadable."""
    files = {
        **workload_bundle.files(variant, workload_bundle.CHECKPOINT_FORMATS),
        f"{NO_RUN_ENTRY}.py": NO_RUN_SOURCE,
    }
    with tempfile.TemporaryDirectory() as out:
        return workload_bundle.pack(Path(out), files).read_bytes()


@cache
def _bundle(name: str, variant: int) -> tuple[bytes, str]:
    """The bytes and the file name of the bundle `name` at `variant`, built by the bundle tool."""
    return bundle_bytes(f"{name}:{variant}"), f"{name}-{variant}.tar"


def source_reference(name: str, variant: int = 0) -> dict:
    """The content-addressed reference of bundle `name` at `variant`."""
    data, file_name = _bundle(name, variant)
    sha = hashlib.sha256(data).hexdigest()
    return {
        "uri": f"s3://dsy-sources/sha256/{sha[:2]}/{sha}",
        "sha256": sha,
        "size": len(data),
        "name": file_name,
        "kind": "source",
    }


def cache_key(source: dict, entry: str = REAL_ENTRY) -> str:
    """The compile cache key of `source` at `entry`, under the toolchain of the catalogue."""
    versions = load_catalogue()["versions"]
    lock = hashlib.sha256(workload_bundle.LOCKFILE).hexdigest()
    return compile_cache_key(
        source["sha256"], lock, versions["componentize_py"], versions["wit"], entry
    )


def variants(shape: Shape) -> list[dict]:
    """The source of each of the V variants of the bundle of `shape`, distinct in bytes."""
    return [source_reference(shape.bundle.name, v) for v in range(shape.bundle.variants)]


def parameter_type(value) -> str | None:
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return "string-list"
    return PARAMETER_TYPES.get(type(value))


def has_template(shape: Shape) -> bool:
    """An aggregate-only shape is a job over stored results, which has no per-job template."""
    return shape.aggregate != "aggregate_only"


def template(shape: Shape, variant: int = 0) -> dict:
    """The template of one job of `shape`: `chains` compile and simulate pairs and, with an
    aggregate, one aggregate task over every simulate result. The last `failing_chains` chains
    compile an entry that has no Run class."""
    run_timeout_s = LEVEL0_TIMEOUT_S
    if shape.nominal_duration_s and shape.level:
        stretch = PACED_RUN_SLACK if shape.workload == "paced_sim" else 1 / SIM_CPU
        run_timeout_s = max(LEVEL0_TIMEOUT_S, math.ceil(shape.nominal_duration_s * stretch))
    parameters = {"seed": "seed"}
    parameters.update({k: parameter_type(v) or "string" for k, v in shape.parameters.items()})
    args = {**workload_args(shape), **{key: {"param": key} for key in shape.parameters}}
    source = source_reference(shape.bundle.name, variant)
    tasks: dict = {}
    for n in range(shape.chains):
        failing = n >= shape.chains - shape.failing_chains
        tasks[f"c{n}-build"] = {
            "type": "compile",
            "params": {
                "source": source,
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


def chain_inputs(shape: Shape, seed: int, parameters: dict | None = None) -> dict:
    """The simulate params of each chain of a job at `seed` with the job's `parameters`, and None
    for a chain whose compile fails."""
    args = {**workload_args(shape), **{**shape.parameters, **(parameters or {})}}
    params = {"workload": shape.workload or "echo", "seed": seed, "args": args}
    return {
        f"c{n}-sim": None if n >= shape.chains - shape.failing_chains else params
        for n in range(shape.chains)
    }


def expected_job_digest(shape: Shape, seed: int, parameters: dict | None = None) -> str:
    """The digest the result of a chain of a job must carry."""
    params = next(p for p in chain_inputs(shape, seed, parameters).values() if p)
    return expected_digest(params["workload"], seed, params["args"])


def expected_job_summary(shape: Shape, seed: int, parameters: dict | None = None) -> dict:
    """The summary the aggregate of a job must write, over the chains that succeed, with the
    failed chains in `missing`."""
    return expected_summary(shape.aggregate, {}, chain_inputs(shape, seed, parameters))


def check(shape: Shape, profile):
    """The report of `dsy_jobcheck.validate` over the template of `shape` under `profile`."""
    return check_template(json.dumps(template(shape)).encode(), profile)


def hint(report, profile) -> str:
    """The class (`short` or `long`) that the critical path bound of a valid template gives."""
    return class_hint(stats(compile_plan(report.document, profile), profile), profile)
