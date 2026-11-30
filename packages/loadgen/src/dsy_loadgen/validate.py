"""Every check of `dsy-load validate`: the file against the models, then the checks that need the
platform's own libraries (the limits profile, the tenancy profile, the plan statistics). It reads
package data only and makes no network call."""

import json
from math import gcd

import yaml
from dsy_broker.models import TenancyProfile
from dsy_broker.tenancy import load as load_tenancy
from dsy_dispatchapi.models import ENTRIES_MAX, ENTRY_LINE_MAX_BYTES, SEED_MAX
from dsy_jobdoc.profile import LimitsFile, LimitsProfile, PoolTable, Slot
from dsy_jobstate.models import CONTRACT as JOBSTATE_CONTRACT
from dsy_workflow.contract import pools

from . import shapes
from .matrix import overrides
from .models import Scenario
from .scenario import VERIFY_MAX_JOBS, Finding, parse


def limits_profile(name: str) -> LimitsProfile:
    """The limits profile `name`, with the `ci` pool table of the temporal contract as the API
    reads it. Raises KeyError for a name the limits file lacks."""
    file = LimitsFile.model_validate(
        yaml.safe_load((JOBSTATE_CONTRACT / "limits.yaml").read_text())
    )
    table = PoolTable(
        **{
            pool: Slot(cpu_milli=slot.cpu_milli, memory_mib=slot.memory_mib)
            for pool, slot in pools().pools.items()
        }
    )
    return LimitsProfile(name=name, pools=table, **file.profiles[name].model_dump())


def _platform(scenario: Scenario) -> tuple[LimitsProfile, TenancyProfile] | Finding:
    try:
        return limits_profile(scenario.platform), load_tenancy(scenario.platform)
    except KeyError:
        return Finding(
            "unknown-platform", "platform", f"{scenario.platform} is not a platform profile"
        )


def _tenants(scenario: Scenario, limits, tenancy: TenancyProfile) -> list[Finding]:
    found = []
    for i, tenant in enumerate(scenario.tenants):
        where = f"tenants.{i}"
        if tenant.name not in tenancy.tenants:
            known = ", ".join(tenancy.tenants)
            found.append(
                Finding("unknown-tenant", f"{where}.name", f"{tenant.name} is not one of {known}")
            )
        if tenant.priority_class not in tenancy.priority_classes:
            known = ", ".join(tenancy.priority_classes)
            found.append(
                Finding(
                    "unknown-priority-class",
                    f"{where}.priority_class",
                    f"{tenant.priority_class} is not one of {known}",
                )
            )
        if tenant.job_class not in limits.classes:
            found.append(
                Finding(
                    "unknown-job-class",
                    f"{where}.job_class",
                    f"{tenant.job_class} is not one of {', '.join(limits.classes)}",
                )
            )
    return found


def _shapes(scenario: Scenario, limits) -> tuple[list[Finding], dict[str, str]]:
    """The template findings of each shape, and the class hint of each shape that is valid."""
    found, hints = [], {}
    for i, shape in enumerate(scenario.shapes):
        if not shapes.has_template(shape):
            continue
        for key, value in shape.parameters.items():
            if shapes.parameter_type(value) is None:
                found.append(
                    Finding(
                        "unsupported-parameter",
                        f"shapes.{i}.parameters.{key}",
                        "a parameter is a boolean, an integer, a string or a list of strings",
                    )
                )
        report = shapes.check(shape, limits)
        found += [
            Finding(issue.code, f"shapes.{i}.template{issue.path}", issue.message)
            for issue in report.issues
        ]
        if report.ok:
            hints[shape.name] = shapes.hint(report, limits)
    return found, hints


def _class_hints(scenario: Scenario, hints: dict[str, str], limits) -> list[Finding]:
    rank = {name: n for n, name in enumerate(limits.classes)}
    return [
        Finding(
            "class-below-hint",
            f"tenants.{i}.job_class",
            f"{tenant.job_class} is below the {hints[tenant.shape]} that the critical path of "
            f"{tenant.shape} gives",
        )
        for i, tenant in enumerate(scenario.tenants)
        if tenant.shape in hints
        and tenant.job_class in rank
        and rank[tenant.job_class] < rank[hints[tenant.shape]]
    ]


def _verify(scenario: Scenario) -> list[Finding]:
    asked = [("verify", scenario.verify, scenario.jobs)] + [
        (
            f"points.{i}",
            scenario.verify if point.verify is None else point.verify,
            point.jobs or scenario.jobs,
        )
        for i, point in enumerate(scenario.points)
    ]
    found = []
    for path, fraction, jobs in asked:
        if fraction and jobs > VERIFY_MAX_JOBS:
            found.append(
                Finding(
                    "verify-above-scale",
                    path,
                    f"verify {fraction} of {jobs} jobs, results are read back for at most "
                    f"{VERIFY_MAX_JOBS} jobs",
                )
            )
    if any(fraction for _, fraction, _ in asked):
        found += [
            Finding(
                "verify-without-aggregate",
                f"shapes.{i}.aggregate",
                f"{shape.name} writes no summary to read back",
            )
            for i, shape in enumerate(scenario.shapes)
            if shape.aggregate == "none"
        ]
    return found


def _overlap(a: tuple[int, int, int], b: tuple[int, int, int]) -> bool:
    """Whether two progressions (start, stop, every) share a number, by the Chinese remainder
    theorem and not by listing them."""
    (a0, a1, ae), (b0, b1, be) = a, b
    g = gcd(ae, be)
    if (b0 - a0) % g:
        return False
    lcm = ae // g * be
    # x = a0 + ae * t with ae * t = b0 - a0 (mod be), solved for t modulo be / g.
    modulus = be // g
    t = ((b0 - a0) // g * pow(ae // g, -1, modulus)) % modulus if modulus > 1 else 0
    x = a0 + ae * t
    low = max(a0, b0)
    if x < low:
        x += (low - x + lcm - 1) // lcm * lcm
    return x < min(a1, b1)


def _controls(scenario: Scenario) -> list[Finding]:
    chosen = [
        (
            i,
            (
                c.selector.start,
                scenario.jobs if c.selector.stop is None else c.selector.stop,
                c.selector.every,
            ),
        )
        for i, c in enumerate(scenario.controls)
        if c.selector is not None
    ]
    return [
        Finding(
            "overlapping-selectors",
            f"controls.{later}.selector",
            f"shares a job number with the selector of controls.{earlier}",
        )
        for n, (later, b) in enumerate(chosen)
        for earlier, a in chosen[:n]
        if _overlap(a, b)
    ]


def _pause(scenario: Scenario) -> list[Finding]:
    pauses = [i for i, c in enumerate(scenario.controls) if c.action == "pause"]
    if not pauses or any(s.checkpoint for s in scenario.shapes):
        return []
    return [
        Finding(
            "pause-without-checkpoint",
            f"controls.{i}.action",
            "no shape sets checkpoint, so a pause has no simulate task that saves its state",
        )
        for i in pauses
    ]


def _entry_size(scenario: Scenario) -> list[Finding]:
    """The largest entry line the scenario sends, the last index of a full call with the largest
    seed and the parameters of the shape."""
    last = min(max([scenario.jobs, *(p.jobs or 0 for p in scenario.points)]), ENTRIES_MAX) - 1
    found = []
    for i, shape in enumerate(scenario.shapes):
        entry = {"index": last, "seed": SEED_MAX, "parameters": shape.parameters}
        size = len(json.dumps(entry).encode()) + 1
        if size > ENTRY_LINE_MAX_BYTES:
            found.append(
                Finding(
                    "entry-too-large",
                    f"shapes.{i}.parameters",
                    f"an entry line of {size} bytes, at most {ENTRY_LINE_MAX_BYTES} are allowed",
                )
            )
    return found


def _points(scenario: Scenario) -> list[Finding]:
    if not scenario.points:
        return []
    if scenario.arrival.kind == "hold-depth":
        return [
            Finding(
                "points-with-hold-depth",
                "points",
                "a hold-depth arrival sizes its calls from the live depth, so it has no points",
            )
        ]
    return [
        Finding(
            "point-unused-parameter", f"points.{i}.{name}", f"{scenario.arrival.kind} has no {name}"
        )
        for i, point in enumerate(scenario.points)
        for name in overrides(point, scenario)
    ]


def _warnings(scenario: Scenario) -> list[Finding]:
    if scenario.arrival.kind == "burst" and scenario.jobs > ENTRIES_MAX:
        return [
            Finding(
                "split-into-calls",
                "arrival",
                f"{scenario.jobs} jobs go out as calls of at most {ENTRIES_MAX} entries",
                warning=True,
            )
        ]
    return []


def check(document) -> list[Finding]:
    """Every finding of a scenario document, faults first and warnings last. Empty when it is
    valid. A document that fails the schema reports only that, because no later check can read
    it."""
    scenario, found = parse(document)
    if scenario is None:
        return found
    found += (
        _verify(scenario)
        + _points(scenario)
        + _controls(scenario)
        + _pause(scenario)
        + _entry_size(scenario)
    )
    platform = _platform(scenario)
    if isinstance(platform, Finding):
        found.append(platform)
    else:
        limits, tenancy = platform
        found += _tenants(scenario, limits, tenancy)
        template_findings, hints = _shapes(scenario, limits)
        found += template_findings + _class_hints(scenario, hints, limits)
    return found + _warnings(scenario)
