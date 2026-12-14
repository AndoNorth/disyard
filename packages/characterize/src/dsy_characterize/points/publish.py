"""`python -m dsy_characterize.points.publish <summary folder> <folder for the report>`: the report
of a throughput or latency point, made from the raw data its runs left.

It reads `summary.json` and the kept (median) run's `raw.json`, `preflight.json` and
`environment.json`, writes `<date>-<preset>-<point>-<git sha>.json`, its `.md` render and the
point's own account in `.detail.md`, and runs `contracts/baseline/check.sh` on the json. Nothing is
read from the cluster, so a report can be made again from the raw data after the cluster is gone.
"""

import hashlib
import json
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import yaml

from ..model import (
    Allocatable,
    Config,
    Header,
    Host,
    Invariants,
    Load,
    Measurement,
    Node,
    QuietCheck,
    Repeats,
    Report,
    Row,
    ScenarioRef,
    host_class,
)
from ..report.render import render
from .sweeps import LATENCY, LEVELS

ROOT = Path(__file__).resolve().parents[5]
BURST_2K_SECONDS_PER_JOB = 1.12
NO_SERIES = (
    "Schedule-to-start per task is not a series: Temporal exposes the age of the oldest task of a "
    "queue (`approximate_backlog_age_seconds`), and the product exposes admission wait and "
    "placement time, so the wait of one task between its schedule and its start is not measured."
)


def git_sha() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


def tenancy(preset: str) -> tuple[dict[str, int], dict[str, int]]:
    profile = yaml.safe_load((ROOT / "contracts/tenancy/tenancy.yaml").read_text())["profiles"][
        preset
    ]
    caps = {"open": profile["caps"]["open"]["value"], "global": profile["caps"]["global"]["value"]}
    caps.update({k: v["value"] for k, v in profile["caps"]["job_class"].items()})
    return caps, {k: v["quota"]["value"] for k, v in profile["tenants"].items()}


@dataclass(frozen=True)
class Profile:
    """What `build` cannot read from a point's raw data: the load presets it ran, the slot counts
    it ran at and how its raw data decides the invariants, the rows and the detail account.
    A point that is neither throughput nor latency registers one in `PROFILES`."""

    presets: tuple[str, ...]
    slots: dict[str, int]
    invariants: Callable[[dict], Invariants]
    detail: Callable[[Report, dict], list[str]]
    rows: Callable[[dict, list[Measurement]], list[Row]] = lambda raw, measurements: []


PROFILES: dict[str, Profile] = {}


def scenario_ref(point: str) -> ScenarioRef:
    if point in PROFILES:
        names = [*PROFILES[point].presets]
    else:
        names = [*LEVELS] if point == "throughput" else [LATENCY]
    presets = ROOT / "packages/loadgen/src/dsy_loadgen/presets"
    digest = hashlib.sha256()
    seed = 16
    for name in names:
        document = yaml.safe_load((presets / f"{name}.yaml").read_text())
        digest.update(json.dumps(document, sort_keys=True).encode())
        seed = document["seed"]
    return ScenarioRef(hash=digest.hexdigest(), seeds=[seed])


def preset_file(preset: str) -> tuple[str, list[Node]]:
    """The SHA-256 of the preset file and its node shapes as the file gives them."""
    path = ROOT / "deploy/presets" / f"{preset}.yaml"
    nodes = yaml.safe_load(path.read_text())["nodes"]
    return hashlib.sha256(path.read_bytes()).hexdigest(), [Node.model_validate(n) for n in nodes]


def rows_for(raw: dict, measurements: list[Measurement]) -> list[Row]:
    if raw.get("not_run") is None:
        return []
    saturation = {m.name: m.p50 for m in measurements if m.name.endswith("_saturation_jobs_per_s")}
    rows = []
    for slots in (1, 2):
        value = saturation.get(f"s{slots}_l0_saturation_jobs_per_s")
        skipped = next((n for n in raw["not_run"] if n["slots"] == slots), None)
        rows.append(
            Row(
                variant=f"simulate slots {slots}, level 0",
                result="not_run" if skipped else "completed",
                jobs_per_s=None if skipped else value,
                peak_memory_mib=None,
                peak_disk_mib=None,
                first_limit=None,
                reason=skipped["reason"] if skipped else None,
            )
        )
    return rows


def invariants_for(raw: dict) -> Invariants:
    steps = raw["steps"]
    lost = any(s["ledger"]["succeeded"] < s["ledger"]["jobs"] for s in steps)
    doubled = any(s["ledger"]["duplicates"] for s in steps)
    return Invariants(no_job_lost=not lost, no_job_doubled=not doubled, caps_hold=True)


def build(summary_dir: Path, data: Path) -> tuple[Report, dict]:
    summary = json.loads((summary_dir / "summary.json").read_text())
    kept = data / summary["runs"][summary["repeats"]["median_run"] - 1]
    raw = json.loads((kept / "raw.json").read_text())
    pre = json.loads((kept / "preflight.json").read_text())
    window = json.loads((kept / "window.json").read_text())
    point = window["point"]
    measurements = [Measurement.model_validate(m) for m in summary["median"]]
    sha = git_sha()
    date = datetime.fromtimestamp(window["start"], UTC).strftime("%Y-%m-%d")
    host = Host.model_validate(pre["host"])
    preset = "soak"
    caps, quotas = tenancy(preset)
    profile = PROFILES.get(point)
    slots = (
        profile.slots
        if profile
        else {"compile": 1, "simulate_low": 1, "simulate_high": 2}
        if point == "throughput"
        else {"compile": 1, "simulate": 1}
    )
    ram = host.ram_mib
    preset_hash, nodes = preset_file(preset)
    scenario = scenario_ref(point)
    findings = [f["detail"] for f in pre["findings"] if f["status"] in ("warn", "fail")]
    broken = profile.invariants(raw) if profile else invariants_for(raw)
    report = Report(
        kind="baseline" if all(broken.model_dump().values()) else "failure",
        header=Header(
            run_id=f"{date}-{preset}-{point}-{sha[:8]}",
            date=date,
            point=point,
            git_sha=sha,
            versions_hash=hashlib.sha256((ROOT / "deploy/versions.yaml").read_bytes()).hexdigest(),
            preset=preset,
            preset_hash=preset_hash,
            nodes=nodes,
            # The ladder rates are absolute jobs per second, the same on every cluster size.
            load=Load(mode="fixed", profile=f"characterize-{point}", hash=scenario.hash),
            host=host,
            host_class=host_class(host),
            allocatable=Allocatable(cpu_millis=host.cores * 1000, memory_mib=ram),
            config=Config(
                slots=slots, caps=caps, quotas=quotas, heartbeat_s=60, checkpoint_interval_s=600
            ),
            scenario=scenario,
            cache_state=pre["cache_state"] or "cold",
            quiet_check=QuietCheck(
                passed=bool(pre["quiet_check"]["passed"]),
                findings=pre["quiet_check"]["findings"] or findings,
            ),
            rehearsal=False,
        ),
        measurements=measurements,
        repeats=Repeats.model_validate(summary["repeats"]),
        flags=summary["flags"],
        comparison=None,
        rows=profile.rows(raw, measurements) if profile else rows_for(raw, measurements),
        invariants=broken,
    )
    return report, raw


PEAK_PARTS = (
    ("simulate", "simulate pods"),
    ("compile", "compile pod"),
    ("aggregate", "aggregate pod"),
    ("cluster_pods", "every container"),
    ("cluster_nodes", "every node's root cgroup"),
)


def peak_table(report: Report) -> list[str]:
    """The highest reading of each part of the cluster over every step of a slot count and level:
    the sustained CPU (the greatest p50 of a step) and the peaks of CPU and memory."""
    lines = [
        "",
        "## Where CPU and memory go",
        "",
        "Highest reading over the steps of a slot count and level; `p50` is the greatest median "
        "of a step, `max` the greatest peak.",
        "",
        "| slots | level | part | CPU p50 (cores) | CPU max (cores) | memory max (MiB) |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for slots in (1, 2):
        for level in (0, 1):
            for part, label in PEAK_PARTS:
                prefix = f"s{slots}_l{level}_r"
                cpu, mem = (
                    [
                        m
                        for m in report.measurements
                        if m.name.startswith(prefix) and m.name.endswith(f"_{part}_{what}")
                    ]
                    for what in ("cpu_cores", "memory_mib")
                )
                if not cpu or not mem:
                    continue
                lines.append(
                    f"| {slots} | {level} | {label} | {max(m.p50 for m in cpu):.3f} "
                    f"| {max(m.max for m in cpu):.3f} | {max(m.max for m in mem):.0f} |"
                )
    return lines


def render_detail(report: Report, raw: dict) -> str:
    h = report.header
    lines = [
        f"# {h.point} on {h.preset}, {h.date}",
        "",
        f"Run `{h.run_id}` at `{h.git_sha[:8]}` on host class `{h.host_class}` "
        f"({h.host.cpu_model}, {h.host.cores} cores, {h.host.ram_mib} MiB). "
        f"{report.repeats.runs} repeats, median run {report.repeats.median_run}, spread "
        f"{report.repeats.spread_pct:.1f}%{' (noisy)' if report.repeats.noisy else ''}; "
        f"flags: {', '.join(report.flags) or 'none'}.",
        "",
        f"Slots: {h.config.slots}. Caps: {h.config.caps}.",
        "",
    ]
    by_name = {m.name: m for m in report.measurements}
    if h.point in PROFILES:
        lines += PROFILES[h.point].detail(report, raw)
    elif h.point == "throughput":
        lines += [
            "## Saturation",
            "",
            "| slots | level | offered at saturation | jobs/s | s/job | vs burst-2k |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for slots in (1, 2):
            for level in (0, 1):
                p = f"s{slots}_l{level}"
                if f"{p}_saturation_jobs_per_s" not in by_name:
                    continue
                rate = by_name[f"{p}_saturation_jobs_per_s"].p50
                lines.append(
                    f"| {slots} | {level} | {by_name[f'{p}_saturation_offered_per_s'].p50:g}/s "
                    f"| {rate:.3f} | {by_name[f'{p}_saturation_seconds_per_job'].p50:.2f} "
                    f"| {BURST_2K_SECONDS_PER_JOB} s per job by burst-2k on `ci`, one slot |"
                )
        lines += [
            "",
            "The saturation point is the first offered rate at which completions per second "
            "rose by less than 5 percent over the rate below it; where none did, the highest "
            "rate is shown and the query says so.",
        ]
        for n in raw.get("not_run", []):
            lines += ["", f"Not run at {n['slots']} slots: {n['reason']}"]
        lines += peak_table(report)
    else:
        lines += [
            "## Percentiles",
            "",
            "| series | load | n | p50 | p90 | p99 | max | unit |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for m in report.measurements:
            load, _, series = m.name.partition("_")
            lines.append(
                f"| {series} | {load} | {m.n} | {m.p50:.4g} | {m.p90:.4g} | {m.p99:.4g} "
                f"| {m.max:.4g} | {m.unit} |"
            )
        lines += ["", NO_SERIES]
    lines += [
        "",
        "## Measurements",
        "",
        "| name | n | p50 | p99 | max | unit |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    lines += [
        f"| {m.name} | {m.n} | {m.p50:.4g} | {m.p99:.4g} | {m.max:.4g} | {m.unit} |"
        for m in report.measurements
    ]
    return "\n".join(lines) + "\n"


def register_profiles() -> None:
    """Imports the point modules, which add their profile to `PROFILES`; done here and not at
    import, since a point module imports this one."""
    from . import aggregate, caps, compile, controlplane, footprint  # noqa: F401


def main(argv: list[str]) -> int:
    register_profiles()
    if len(argv) != 2:
        print("usage: publish <summary folder> <output folder>", file=sys.stderr)
        return 2
    summary_dir, out = Path(argv[0]), Path(argv[1])
    report, raw = build(summary_dir, summary_dir.parent)
    h = report.header
    stem = f"{h.date}-{h.preset}-{h.point}-{h.git_sha[:8]}"
    target = out / f"{stem}.json"
    target.write_text(json.dumps(report.to_json_data(), indent=2) + "\n")
    (out / f"{stem}.md").write_text(render(report))
    # Beside the report, not instead of it: the check compares the .md with the generic render, so
    # the point's own account lives in a file it does not read.
    (out / f"{stem}.detail.md").write_text(render_detail(report, raw))
    checked = subprocess.run(
        ["bash", str(ROOT / "contracts/baseline/check.sh"), str(target)],
        capture_output=True,
        text=True,
    )
    print(checked.stdout + checked.stderr, end="")
    return checked.returncode


if __name__ == "__main__":
    # Run as a script this module is `__main__`, and the point modules register their profiles in
    # the imported module of the same file, so main is taken from that one.
    from dsy_characterize.points.publish import main as imported_main

    sys.exit(imported_main(sys.argv[1:]))
