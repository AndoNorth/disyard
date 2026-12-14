"""The footprint point: memory and CPU of every long-lived component of the cluster idle and under
the half-capacity load of the latency point, the disk of each store, and the cost of the Pyroscope
agent as the difference between two runs of the same load with the agent on and off.

`sweep_footprint` does what a run does on the cluster, over a `Live` and a `Facts`;
`measure_footprint` is pure over what the sweep kept,
so the numbers are made again from the raw data."""

import json
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dsy_loadgen import matrix

from ..model import Invariants, Measurement, Report
from ..registry import Context
from ..report.collect import CollectError, Series, Window, measure_series
from . import publish
from .live import CONTEXT, Live, StepFailed
from .measure import scalar
from .sweeps import SCRAPE_SETTLE_S, load_points, warm_up

ROOT = Path(__file__).resolve().parents[5]
DOCS = ROOT / "docs/characterization"
PRESET = "characterize-footprint"
IDLE_S = 300.0
LOAD_SECONDS = 600.0
MIN_JOBS = 30
STEP_S = 15
# A component whose peak reaches this share of its limit is named as a candidate for a value PR.
LIMIT_SHARE = 0.8
PROFILER_ENV = "DSY_PYROSCOPE_ADDRESS"
PHASES = ("idle", "load", "load_plain")
NAMESPACES = (
    "dsy-control",
    "dsy-infra",
    "dsy-obs",
    "dsy-workers",
    "dsy-node-reader",
    "kube-system",
)
WORKER_ROLES = {
    "compile-worker": "compile",
    "simulate-worker": "simulate",
    "aggregate-worker": "aggregate",
}
NAMESPACE_ROLES = {
    "dsy-control": "control-plane",
    "dsy-infra": "infra",
    "dsy-obs": "obs",
    "dsy-node-reader": "system",
    "kube-system": "system",
}
KINDS = ("deployments", "statefulsets", "daemonsets")
POD_SUFFIX = {
    "Deployment": "[a-z0-9]+-[a-z0-9]{5}",
    "StatefulSet": "[0-9]+",
    "DaemonSet": "[a-z0-9]{5}",
}
PROVISIONER = "/var/local-path-provisioner"


@dataclass(frozen=True)
class Component:
    name: str
    namespace: str
    kind: str
    role: str
    instrumented: bool
    requests: dict[str, float]
    limits: dict[str, float]
    # The pod's persistent volumes, as the claim names of the component's namespace.
    claims: tuple[str, ...] = ()

    @property
    def slug(self) -> str:
        return self.name.replace("-", "_")

    @property
    def pods(self) -> str:
        return f"{self.name}-{POD_SUFFIX[self.kind]}"


@dataclass
class Facts:
    """What the point reads and changes on the cluster beyond the load: each field is replaced in a
    test."""

    components: Callable[[], list[Component]]
    # Disk in MiB of each claim by `<namespace>/<claim>`.
    disk_mib: Callable[[], dict[str, float]]
    # Turns the profiler of every instrumented component on or off and waits for the rollout; on
    # restores each component's own address.
    set_profiling: Callable[[list[Component], bool], None]
    preset_file: Callable[[str], dict] = lambda preset: yaml.safe_load(
        (ROOT / "deploy/presets" / f"{preset}.yaml").read_text()
    )
    half_capacity: Callable[[], float] = lambda: half_capacity_from_reports(DOCS)
    notes: list[str] = field(default_factory=list)


def cpu_cores(value: str) -> float:
    return float(value[:-1]) / 1000 if value.endswith("m") else float(value)


def memory_mib(value: str) -> float:
    for suffix, factor in (("Ki", 1 / 1024), ("Mi", 1), ("Gi", 1024)):
        if value.endswith(suffix):
            return float(value[: -len(suffix)]) * factor
    return float(value) / 1048576


def role_of(namespace: str, name: str) -> str:
    if namespace == "dsy-workers":
        return WORKER_ROLES.get(name, "workers-other")
    return NAMESPACE_ROLES[namespace]


def component_of(item: dict, kind: str) -> Component:
    meta, pod = item["metadata"], item["spec"]["template"]["spec"]
    containers = pod["containers"]
    resources = containers[0].get("resources", {})

    def read(entry: dict) -> dict[str, float]:
        out = {}
        if "cpu" in entry:
            out["cpu"] = cpu_cores(entry["cpu"])
        if "memory" in entry:
            out["memory"] = memory_mib(entry["memory"])
        return out

    claims = tuple(
        v["persistentVolumeClaim"]["claimName"]
        for v in pod.get("volumes", [])
        if "persistentVolumeClaim" in v
    ) + tuple(
        f"{t['metadata']['name']}-{meta['name']}-0"
        for t in item["spec"].get("volumeClaimTemplates", [])
    )
    return Component(
        name=meta["name"],
        namespace=meta["namespace"],
        kind=kind,
        role=role_of(meta["namespace"], meta["name"]),
        instrumented=any(e["name"] == PROFILER_ENV for c in containers for e in c.get("env", [])),
        requests=read(resources.get("requests", {})),
        limits=read(resources.get("limits", {})),
        claims=claims,
    )


def _kubectl(*args: str) -> Any:
    done = subprocess.run(
        ["kubectl", f"--context={CONTEXT}", *args], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise StepFailed(f"kubectl {' '.join(args)}: {done.stderr.strip()}")
    return json.loads(done.stdout) if done.stdout.strip().startswith(("{", "[")) else done.stdout


def read_components() -> list[Component]:
    found = []
    kinds = {"deployments": "Deployment", "statefulsets": "StatefulSet", "daemonsets": "DaemonSet"}
    for resource in KINDS:
        for item in _kubectl("get", resource, "-A", "-o", "json")["items"]:
            if item["metadata"]["namespace"] in NAMESPACES:
                found.append(component_of(item, kinds[resource]))
    return sorted(found, key=lambda c: (c.namespace, c.name))


def read_disk_mib() -> dict[str, float]:
    """The bytes under each claim's directory on its node, read with `du` in the node container:
    the kubelet reports no volume stats for a local-path claim."""
    volumes = {
        (v["spec"]["claimRef"]["namespace"], v["spec"]["claimRef"]["name"]): v
        for v in _kubectl("get", "pv", "-o", "json")["items"]
        if "claimRef" in v["spec"]
    }
    out = {}
    for (namespace, claim), volume in sorted(volumes.items()):
        node = volume["spec"]["nodeAffinity"]["required"]["nodeSelectorTerms"][0][
            "matchExpressions"
        ][0]["values"][0]
        path = volume["spec"].get("local", volume["spec"].get("hostPath"))["path"]
        done = subprocess.run(
            ["docker", "exec", node, "du", "-sk", path], capture_output=True, text=True
        )
        if done.returncode == 0:
            out[f"{namespace}/{claim}"] = int(done.stdout.split()[0]) / 1024
    return out


def set_profiler(components: list[Component], enabled: bool, originals: dict[str, str]) -> None:
    targets = [c for c in components if c.instrumented]
    for c in targets:
        ref = f"{c.kind.lower()}/{c.name}"
        if enabled:
            _kubectl("-n", c.namespace, "set", "env", ref, f"{PROFILER_ENV}={originals[c.name]}")
        else:
            _kubectl("-n", c.namespace, "set", "env", ref, f"{PROFILER_ENV}-")
    for c in targets:
        _kubectl(
            "-n", c.namespace, "rollout", "status", f"{c.kind.lower()}/{c.name}", "--timeout=600s"
        )


def kube_facts() -> Facts:
    originals: dict[str, str] = {}
    for c in read_components():
        if c.instrumented:
            spec = _kubectl("-n", c.namespace, "get", f"{c.kind.lower()}/{c.name}", "-o", "json")
            env = spec["spec"]["template"]["spec"]["containers"][0]["env"]
            originals[c.name] = next(e["value"] for e in env if e["name"] == PROFILER_ENV)
    return Facts(
        components=read_components,
        disk_mib=read_disk_mib,
        set_profiling=lambda comps, on: set_profiler(comps, on, originals),
    )


def half_capacity_from_reports(docs: Path) -> float:
    """Half of the capacity the newest latency report measured, in jobs per second."""
    for path in sorted(docs.glob("*-latency-*.json"), reverse=True):
        report = json.loads(path.read_text())
        for m in report.get("measurements", []):
            if m["name"] == "saturation_capacity_jobs_per_s":
                return m["p50"] / 2
    raise StepFailed(f"no latency report with saturation_capacity_jobs_per_s in {docs}")


def allocation(preset: dict, obs: bool = True) -> dict[str, dict[str, float]]:
    """CPU cores and memory in MiB each role is allotted by the preset. With observability on the
    obs node is replaced by the whole stack's size, which is how the preset sums to its envelope."""
    out: dict[str, dict[str, float]] = {}
    for node in preset["nodes"]:
        out[node["role"]] = {
            "cpu": node["count"] * node["cpus"],
            "memory": node["count"] * node["memory_mib"],
        }
    if obs and "obs_stack" in preset:
        out["obs"] = {
            "cpu": preset["obs_stack"]["cpus"],
            "memory": preset["obs_stack"]["memory_mib"],
        }
    elif not obs:
        out.pop("obs", None)
    return out


def regex(components: list[Component]) -> str:
    return "|".join(sorted({c.pods for c in components}))


def usage_series(key: str, selector: str) -> list[Series]:
    pods = f'pod=~"{selector}",container!=""'
    return [
        Series(
            f"{key}_cpu_cores",
            "cores",
            f"sum(rate(container_cpu_usage_seconds_total{{{pods}}}[1m]))",
        ),
        Series(
            f"{key}_memory_mib",
            "MiB",
            f"sum(container_memory_working_set_bytes{{{pods}}})/1048576",
        ),
    ]


def phase_series(components: list[Component]) -> list[Series]:
    series = usage_series("total", regex(components))
    for role in sorted({c.role for c in components}):
        series += usage_series(
            f"role_{role.replace('-', '_')}", regex([c for c in components if c.role == role])
        )
    for c in components:
        series += usage_series(c.slug, c.pods)
    return series


def read_phase(
    fetch: Callable[[str, float, float, int], list[dict]],
    components: list[Component],
    start: float,
    end: float,
) -> dict:
    series: dict[str, Any] = {}
    for s in phase_series(components):
        try:
            series[s.name] = {
                "unit": s.unit,
                "query": s.query,
                "answer": fetch(s.query, start, end, STEP_S),
            }
        except Exception as error:
            series[s.name] = {"unit": s.unit, "query": s.query, "error": str(error)}
    return {"window": [start, end], "series": series}


def load_step(half: float) -> tuple[Any, Any]:
    scenario, points = load_points(PRESET)
    point = points[0].model_copy(
        update={
            "rate_per_s": half,
            "jobs": max(MIN_JOBS, round(half * LOAD_SECONDS)),
        }
    )
    return scenario, point


def sweep_footprint(
    ctx: Context,
    live: Live,
    fetch: Callable[[str, float, float, int], list[dict]],
    facts: Facts | None = None,
    presets: Path | None = None,
) -> dict:
    """Idle, then the half-capacity load with the profiler on, then the same load, seed and rate
    with the profiler off; the profiler is switched back on at the end whatever happened."""
    facts = facts or kube_facts()
    components = facts.components()
    half = facts.half_capacity()
    scenario, point = load_step(half)
    derived = matrix.derive(scenario, point)
    stamp = ctx.data_dir.name.removeprefix("footprint-")
    raw: dict[str, Any] = {
        "components": [c.__dict__ | {"claims": list(c.claims)} for c in components],
        "half_rate_per_s": half,
        "jobs": derived.jobs,
        "preset": facts.preset_file(ctx.preset),
        "obs": True,
        "phases": {},
        "disk_mib": {},
    }
    (ctx.data_dir / "expected_replicas.json").write_text("{}")

    start = live.now()
    live.sleep(IDLE_S)
    end = live.now()
    raw["phases"]["idle"] = read_phase(fetch, components, start, end)
    raw["disk_mib"]["idle"] = facts.disk_mib()

    def loaded(phase: str, run_id: str) -> None:
        begin = live.now()
        run = live.run_step(derived, run_id)
        finish = live.now()
        raw["phases"][phase] = read_phase(fetch, components, begin, finish) | {
            "ledger": {
                "jobs": run.jobs,
                "succeeded": run.succeeded,
                "duplicates": run.duplicates,
                "accepted_at": run.accepted_at,
                "terminal_at": run.terminal_at,
            }
        }
        live.sleep(SCRAPE_SETTLE_S)
        raw["disk_mib"][phase] = facts.disk_mib()

    warm_up(live, scenario, point, f"fpt-{stamp}-warm")
    loaded("load", f"fpt-{stamp}-on")
    try:
        facts.set_profiling(components, False)
        warm_up(live, scenario, point, f"fpt-{stamp}-warm-off")
        loaded("load_plain", f"fpt-{stamp}-off")
    finally:
        facts.set_profiling(components, True)
    return raw


def window_of(phase: dict) -> Window:
    return Window(*phase["window"], warmup_s=0)


def phase_measurements(phase: dict) -> dict[str, Measurement]:
    out = {}
    for raw_name, entry in phase["series"].items():
        if "error" in entry:
            continue
        # A role such as control-plane has a hyphen, which a measurement name refuses.
        name = raw_name.replace("-", "_")
        try:
            out[name] = measure_series(
                Series(name, entry["unit"], entry["query"]), entry["answer"], window_of(phase)
            )
        except CollectError:
            continue
    return out


def candidates(raw: dict) -> list[dict]:
    """Each component whose peak memory or CPU in any phase reached `LIMIT_SHARE` of its limit."""
    peaks: dict[str, float] = {}
    for phase in raw["phases"].values():
        for name, m in phase_measurements(phase).items():
            peaks[name] = max(peaks.get(name, 0.0), m.max)
    found = []
    for c in raw["components"]:
        for resource, unit, suffix in (
            ("memory", "MiB", "memory_mib"),
            ("cpu", "cores", "cpu_cores"),
        ):
            limit = c["limits"].get(resource)
            peak = peaks.get(f"{c['name'].replace('-', '_')}_{suffix}")
            if limit and peak is not None and peak >= LIMIT_SHARE * limit:
                found.append(
                    {
                        "component": c["name"],
                        "resource": resource,
                        "peak": peak,
                        "limit": limit,
                        "share": peak / limit,
                        "unit": unit,
                    }
                )
    return found


def measure_footprint(raw: dict) -> list[Measurement]:
    out: list[Measurement] = []
    for phase_name, phase in raw["phases"].items():
        for name, m in phase_measurements(phase).items():
            out.append(m.model_copy(update={"name": f"{phase_name}_{name}"}))
    for c in raw["components"]:
        if "memory" in c["limits"]:
            out.append(
                scalar(
                    f"{c['name'].replace('-', '_')}_memory_limit_mib",
                    "MiB",
                    c["limits"]["memory"],
                    "cluster: the container's memory limit",
                )
            )
        if "cpu" in c["limits"]:
            out.append(
                scalar(
                    f"{c['name'].replace('-', '_')}_cpu_limit_cores",
                    "cores",
                    c["limits"]["cpu"],
                    "cluster: the container's CPU limit",
                )
            )
    for phase, disks in raw["disk_mib"].items():
        for claim, mib in disks.items():
            out.append(
                scalar(
                    f"disk_{claim.split('/')[1].replace('-', '_')}_{phase}_mib",
                    "MiB",
                    mib,
                    "node: du of the claim's directory under the local-path provisioner",
                )
            )
    on, off = raw["phases"].get("load"), raw["phases"].get("load_plain")
    if on and off:
        with_agent, without = phase_measurements(on), phase_measurements(off)
        for c in raw["components"]:
            if not c["instrumented"]:
                continue
            slug = c["name"].replace("-", "_")
            for suffix, unit in (("cpu_cores", "cores"), ("memory_mib", "MiB")):
                key = f"{slug}_{suffix}"
                if key in with_agent and key in without:
                    out.append(
                        scalar(
                            f"profiling_{key}_delta",
                            unit,
                            with_agent[key].p50 - without[key].p50,
                            "median with the agent on minus median with it off, same load and seed",
                        )
                    )
    for item in candidates(raw):
        slug = item["component"].replace("-", "_")
        out.append(
            scalar(
                f"candidate_{slug}_{item['resource']}_share",
                "ratio",
                item["share"],
                f"peak over limit of {item['resource']}, at or above {LIMIT_SHARE}",
            )
        )
    allotted = allocation(raw["preset"], raw["obs"])
    out.append(
        scalar(
            "envelope_cpu_cores",
            "cores",
            sum(a["cpu"] for a in allotted.values()),
            "preset: node CPU limits with the observability stack",
        )
    )
    out.append(
        scalar(
            "envelope_memory_mib",
            "MiB",
            sum(a["memory"] for a in allotted.values()),
            "preset: node memory limits with the observability stack",
        )
    )
    return out


def invariants(raw: dict) -> Invariants:
    steps = [p["ledger"] for p in raw["phases"].values() if "ledger" in p]
    return Invariants(
        no_job_lost=all(s["succeeded"] >= s["jobs"] for s in steps),
        no_job_doubled=not any(s["duplicates"] for s in steps),
        caps_hold=True,
    )


def detail(report: Report, raw: dict) -> list[str]:
    by = {m.name: m for m in report.measurements}
    allotted = allocation(raw["preset"], raw["obs"])
    lines = [
        "## Where CPU and memory go",
        "",
        f"Idle is {IDLE_S:.0f} s with no load; the load is {raw['jobs']} level 0 jobs at "
        f"{raw['half_rate_per_s']:.3g} jobs/s, half of the capacity of the latency report, on one "
        "simulate slot. Values are the median of the samples, peak in brackets.",
        "",
        "| role | allotted CPU | idle CPU | load CPU | allotted memory MiB | idle MiB | load MiB |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]

    def cell(phase: str, key: str) -> str:
        m = by.get(f"{phase}_{key}")
        return "n/a" if m is None else f"{m.p50:.3g} ({m.max:.3g})"

    for role in sorted({c["role"] for c in raw["components"]}):
        a = allotted.get(role)
        key = role.replace("-", "_")
        lines.append(
            f"| {role} | {a['cpu'] if a else 'n/a'} | {cell('idle', f'role_{key}_cpu_cores')} "
            f"| {cell('load', f'role_{key}_cpu_cores')} | {a['memory'] if a else 'n/a'} "
            f"| {cell('idle', f'role_{key}_memory_mib')} "
            f"| {cell('load', f'role_{key}_memory_mib')} |"
        )
    lines.append(
        f"| whole cluster | {sum(a['cpu'] for a in allotted.values()):g} "
        f"| {cell('idle', 'total_cpu_cores')} | {cell('load', 'total_cpu_cores')} "
        f"| {sum(a['memory'] for a in allotted.values()):g} | {cell('idle', 'total_memory_mib')} "
        f"| {cell('load', 'total_memory_mib')} |"
    )
    lines += [
        "",
        "## Components",
        "",
        "| component | role | request CPU | limit CPU | request MiB | limit MiB | idle CPU "
        "| load CPU "
        "| idle MiB | load MiB |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for c in raw["components"]:
        slug = c["name"].replace("-", "_")
        lines.append(
            f"| {c['name']} | {c['role']} | {c['requests'].get('cpu', 'n/a')} "
            f"| {c['limits'].get('cpu', 'n/a')} | {c['requests'].get('memory', 'n/a')} "
            f"| {c['limits'].get('memory', 'n/a')} | {cell('idle', f'{slug}_cpu_cores')} "
            f"| {cell('load', f'{slug}_cpu_cores')} | {cell('idle', f'{slug}_memory_mib')} "
            f"| {cell('load', f'{slug}_memory_mib')} |"
        )
    lines += [
        "",
        "## Disk of each store",
        "",
        "| claim | idle MiB | after the load MiB |",
        "| --- | --- | --- |",
    ]
    for claim in sorted(raw["disk_mib"].get("idle", {})):
        after = raw["disk_mib"].get("load", {}).get(claim)
        lines.append(
            f"| {claim} | {raw['disk_mib']['idle'][claim]:.1f} "
            f"| {'n/a' if after is None else f'{after:.1f}'} |"
        )
    lines += ["", "## Profiling cost", ""]
    if "shared_daemon" in report.flags:
        lines += [
            "The run has the `shared_daemon` flag, so containers outside the cluster shared the "
            "host "
            "and the difference below is not a measurement of the agent alone.",
            "",
        ]
    else:
        lines += ["`shared_daemon` is not set for this run.", ""]
    lines += ["| component | CPU delta (cores) | memory delta (MiB) |", "| --- | --- | --- |"]
    for c in raw["components"]:
        if not c["instrumented"]:
            continue
        slug = c["name"].replace("-", "_")
        cpu, mem = (
            by.get(f"profiling_{slug}_cpu_cores_delta"),
            by.get(f"profiling_{slug}_memory_mib_delta"),
        )
        lines.append(
            f"| {c['name']} | {'n/a' if cpu is None else f'{cpu.p50:+.4f}'} "
            f"| {'n/a' if mem is None else f'{mem.p50:+.1f}'} |"
        )
    lines += ["", "## Candidates for a value PR of #2", ""]
    found = candidates(raw)
    if found:
        lines += [
            f"- {i['component']}: {i['resource']} peak {i['peak']:.3g} {i['unit']} is "
            f"{i['share']:.0%} of its limit {i['limit']:g}"
            for i in found
        ]
    else:
        lines.append("No component reached 80 percent of a limit.")
    lines += ["", "None is filed here."]
    return lines


publish.PROFILES["footprint"] = publish.Profile(
    presets=(PRESET,),
    slots={"compile": 1, "simulate": 1},
    invariants=invariants,
    detail=detail,
)
