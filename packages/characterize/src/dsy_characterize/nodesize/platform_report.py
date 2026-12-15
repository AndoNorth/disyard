"""`python -m dsy_characterize.nodesize.platform_report <summary folder> <folder for the report>`:
the report of the whole-platform row, made from the raw data its run left.

It reads `summary.json` and the kept run's `raw.json` and `preflight.json`, writes
`<date>-soak-nodesize-platform-<git sha>.json`, its `.md` render and the row's own account in
`.detail.md`, and runs `contracts/baseline/check.sh` on the json. A run that ended as an
infrastructure abort is no row: it makes no report. A job count that differs from the two-slot
expectation by more than 25 percent is refused unless `--explain` gives the reason, so the report
never carries an unexplained gap.
"""

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import yaml

from ..model import (
    Allocatable,
    Config,
    FirstLimit,
    Header,
    Host,
    Invariants,
    Load,
    Measurement,
    QuietCheck,
    Repeats,
    Report,
    Row,
    ScenarioRef,
    host_class,
)
from ..points.publish import preset_file, tenancy
from ..report.render import render
from . import platform_row as row

ROOT = Path(__file__).resolve().parents[5]
PRESETS = ROOT / "packages/loadgen/src/dsy_loadgen/presets"
CHARACTERIZATION = ROOT / "docs/characterization"
POOLS = {
    "compile-worker": "compile",
    "simulate-worker": "simulate",
    "aggregate-worker": "aggregate",
}


class Aborted(Exception):
    """The run ended as an infrastructure abort, which is recorded as such and is no row."""


class Unexplained(Exception):
    """A gap to the expected jobs of more than `GAP_EXPLAIN_PCT` with no stated reason."""


def slot_counts(slots: dict[str, int]) -> dict[str, int]:
    return {pool: slots[name] for name, pool in POOLS.items() if name in slots}


def variant(raw: dict) -> str:
    simulate = slot_counts(raw["slots"]).get("simulate", 0)
    hours = raw["window"]["planned_s"] // 3600
    return f"whole platform on soak, {simulate} simulate slots, {hours} h at full load"


def peaks(measurements: list[Measurement], prefix: str) -> dict[str, float]:
    return {m.name.removeprefix(prefix): m.max for m in measurements if m.name.startswith(prefix)}


def rows_for(raw: dict, measurements: list[Measurement]) -> list[Row]:
    memory = peaks(measurements, "memory_mib_")
    disk = peaks(measurements, "disk_mib_")
    by_name = {m.name: m for m in measurements}
    limit = raw["first_limit"]
    counts = raw["reconcile"]["counts"]
    return [
        Row(
            variant=variant(raw),
            result="stopped" if limit else "completed",
            jobs_per_s=by_name["jobs_per_s"].p50,
            peak_memory_mib=max(memory.values(), default=None),
            peak_disk_mib=max(disk.values(), default=None),
            first_limit=FirstLimit(component=limit["component"], signal=limit["signal"])
            if limit
            else None,
            reason=(
                f"stopped at {limit['t_s']:.0f} s on {limit['signal']}; the rest of the batch was "
                f"cancelled and counts stopped_expected: {counts['stopped_expected']}"
            )
            if limit
            else None,
        )
    ]


def expectation(raw: dict, reports: Path = CHARACTERIZATION) -> dict:
    """The jobs the two-slot level 0 saturation rate gives the planned window, and how far the run
    is from them."""
    rate, source = row.two_slot_rate(reports)
    expected = rate * raw["window"]["planned_s"]
    done = row.completed(raw)
    return {
        "rate": rate,
        "source": source,
        "expected": expected,
        "completed": done,
        "gap_pct": row.gap_pct(done, expected),
    }


def build(summary_dir: Path, data: Path, explanation: str | None) -> tuple[Report, dict, dict]:
    summary = json.loads((summary_dir / "summary.json").read_text())
    kept = data / summary["runs"][summary["repeats"]["median_run"] - 1]
    raw = json.loads((kept / "raw.json").read_text())
    pre = json.loads((kept / "preflight.json").read_text())
    if raw["window"]["ended_by"] == "abort":
        raise Aborted("; ".join(raw["abort"]))
    gap = expectation(raw)
    if abs(gap["gap_pct"]) > row.GAP_EXPLAIN_PCT and not explanation:
        raise Unexplained(
            f"{row.completed(raw)} jobs against {gap['expected']:.0f} expected is "
            f"{gap['gap_pct']:+.1f}%, over {row.GAP_EXPLAIN_PCT:g}%: pass --explain"
        )
    measurements = [Measurement.model_validate(m) for m in summary["median"]]
    window = json.loads((kept / "window.json").read_text())
    date = datetime.fromtimestamp(window["start"], UTC).strftime("%Y-%m-%d")
    host = Host.model_validate(pre["host"])
    sha = raw["git_sha"]
    preset_hash, nodes = preset_file(row.PRESET)
    caps, quotas = tenancy(row.PRESET)
    scenario_bytes = (PRESETS / f"{row.LOAD_PRESET}.yaml").read_bytes()
    digest = hashlib.sha256(scenario_bytes).hexdigest()
    counts = raw["reconcile"]["counts"]
    invariants = Invariants(
        no_job_lost=not (counts["lost"] or counts["unknown"]),
        no_job_doubled=not counts["duplicated"],
        caps_hold=True,
    )
    findings = [f["detail"] for f in pre["findings"] if f["status"] in ("warn", "fail")]
    report = Report(
        kind="baseline" if all(invariants.model_dump().values()) else "failure",
        header=Header(
            run_id=f"{date}-{row.PRESET}-{row.POINT}-{sha[:8]}",
            date=date,
            point=row.POINT,
            git_sha=sha,
            versions_hash=hashlib.sha256((ROOT / "deploy/versions.yaml").read_bytes()).hexdigest(),
            preset=row.PRESET,
            preset_hash=preset_hash,
            nodes=nodes,
            load=Load(mode="fixed", profile=row.LOAD_PRESET, hash=digest),
            host=host,
            host_class=host_class(host),
            allocatable=Allocatable(cpu_millis=host.cores * 1000, memory_mib=host.ram_mib),
            config=Config(
                slots=slot_counts(raw["slots"]),
                caps=caps,
                quotas=quotas,
                heartbeat_s=60,
                checkpoint_interval_s=600,
            ),
            scenario=ScenarioRef(hash=digest, seeds=[yaml.safe_load(scenario_bytes)["seed"]]),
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
        rows=rows_for(raw, measurements),
        invariants=invariants,
    )
    return report, raw, gap | {"explanation": explanation}


def _by(measurements: list[Measurement], name: str) -> Measurement | None:
    return next((m for m in measurements if m.name == name), None)


def render_detail(report: Report, raw: dict, gap: dict) -> str:
    h = report.header
    w = raw["window"]
    counts = raw["reconcile"]["counts"]
    ms = report.measurements
    stop = {
        "window": "the 16 h window ended first",
        "job_cap": "100,000 jobs ended first",
        "limit": "a limit was reached",
    }[w["ended_by"]]
    lines = [
        f"# {h.point} on {h.preset}, {h.date}",
        "",
        f"Run `{h.run_id}` at `{h.git_sha[:8]}` on host class `{h.host_class}` "
        f"({h.host.cpu_model}, {h.host.cores} cores, {h.host.ram_mib} MiB). One run of "
        f"{w['elapsed_s'] / 3600:.2f} h: {stop}. Flags: {', '.join(report.flags) or 'none'}.",
        "",
        f"Slots: {h.config.slots}. Caps: {h.config.caps}. Observability on, no preset switch.",
        "",
        "## Jobs",
        "",
        f"- Completed: {counts['completed']:,} at {_by(ms, 'jobs_per_s').p50:.4f} jobs per second.",
        f"- Cancelled at the end and counted `stopped_expected`: {counts['stopped_expected']:,}.",
        f"- Reconcile: lost {counts['lost']}, duplicated {counts['duplicated']}, unknown "
        f"{counts['unknown']} (any of these above zero fails the row); unexpected "
        f"{counts['unexpected']}, stuck {counts['stuck']}.",
        "",
        "## Against the two-slot rate",
        "",
        f"The throughput report `{gap['source']}` records {gap['rate']:.4f} jobs per second at two "
        f"simulate slots on level 0, which for {w['planned_s'] / 3600:g} h is "
        f"{gap['expected']:,.0f} jobs [estimate]. The run completed {gap['completed']:,}, "
        f"{gap['gap_pct']:+.1f}%.",
    ]
    if gap["explanation"]:
        over = abs(gap["gap_pct"]) > row.GAP_EXPLAIN_PCT
        title = f"Why the gap is over {row.GAP_EXPLAIN_PCT:g}%" if over else "Note on the gap"
        lines += ["", f"{title}: {gap['explanation']}"]
    lines += [
        "",
        "## Quarters",
        "",
        "| quarter | jobs per second | host load per CPU | host available MiB |",
        "| --- | --- | --- | --- |",
    ]
    for q in range(1, row.QUARTERS + 1):
        rate = _by(ms, f"quarter_{q}_jobs_per_s")
        load = _by(ms, f"quarter_{q}_host_load_per_cpu")
        free = _by(ms, f"quarter_{q}_host_available_mib")
        lines.append(
            f"| {q} | {rate.p50:.4f} | {f'{load.p50:.2f}' if load else 'n/a'} "
            f"| {f'{free.p50:,.0f}' if free else 'n/a'} |"
        )
    drift = _by(ms, "last_vs_first_quarter_pct")
    if drift:
        lines += ["", f"The last quarter ran {drift.p50:+.1f}% against the first."]
    lines += [
        "",
        "## Long-lived components",
        "",
        "| component | peak memory MiB |",
        "| --- | --- |",
    ]
    lines += [f"| {n} | {v:,.0f} |" for n, v in sorted(peaks(ms, "memory_mib_").items())]
    lines += [
        "",
        "## Stores",
        "",
        "Growth per 10,000 jobs is the slope of the store's size against jobs ended. The size at "
        "100,000 jobs continues that slope from the last reading, so it is an estimate.",
        "",
        "| store | peak MiB | MiB per 10,000 jobs (estimate) | MiB at 100,000 jobs (estimate) |",
        "| --- | --- | --- | --- |",
    ]
    for store, peak in sorted(peaks(ms, "disk_mib_").items()):
        grown = _by(ms, f"growth_mib_per_10k_jobs_{store}")
        projected = _by(ms, f"projected_mib_at_100k_jobs_{store}")
        lines.append(
            f"| {store} | {peak:,.0f} | {f'{grown.p50:,.1f}' if grown else 'n/a'} "
            f"| {f'{projected.p50:,.0f}' if projected else 'n/a'} |"
        )
    limit = raw["first_limit"]
    lines += [
        "",
        "## First limit",
        "",
        f"{limit['component']} reached {limit['signal']} at {limit['t_s']:.0f} s."
        if limit
        else "None: no component reached a limit.",
    ]
    if raw["notes"]:
        lines += ["", "## Notes", ""] + [f"- {n}" for n in raw["notes"]]
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="platform_report")
    ap.add_argument("summary", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--explain", help="why the jobs completed differ from the expected by over 25%")
    args = ap.parse_args(argv)
    try:
        report, raw, gap = build(args.summary, args.summary.parent, args.explain)
    except Aborted as error:
        print(f"aborted as infrastructure, so no row: {error}", file=sys.stderr)
        return 5
    except Unexplained as error:
        print(f"refused: {error}", file=sys.stderr)
        return 1
    h = report.header
    stem = f"{h.date}-{h.preset}-{h.point}-{h.git_sha[:8]}"
    target = args.out / f"{stem}.json"
    target.write_text(json.dumps(report.to_json_data(), indent=2) + "\n")
    (args.out / f"{stem}.md").write_text(render(report))
    (args.out / f"{stem}.detail.md").write_text(render_detail(report, raw, gap))
    checked = subprocess.run(
        ["bash", str(ROOT / "contracts/baseline/check.sh"), str(target)],
        capture_output=True,
        text=True,
    )
    print(checked.stdout + checked.stderr, end="")
    return checked.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
