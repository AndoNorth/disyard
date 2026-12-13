"""The `caps` point: throughput and admission wait as the live jobs approach the global cap, and a
flooding tenant against a quiet one.

The flooding tenant (bulk class) and the steady tenant (standard class) of the `soak` profile run
as two scenarios at once; admission's reads come from its own gauges and counters, and the load
from the ledger of each run. Everything a run measured is kept in the raw data, so the report is
made again from it after the cluster is gone.
"""

import os
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from dsy_loadgen import matrix
from dsy_loadgen.models import Scenario

from ..model import Invariants, Measurement, Report
from ..registry import Context
from ..report.collect import Series, Window
from .live import Live, StepFailed
from .measure import achieved_rate, histogram_measurement, scalar
from .publish import PROFILES, Profile
from .sweeps import PRESETS, _series_measurements, load_points, step_raw

FLOOD = "characterize-caps-flood"
STEADY = "characterize-caps-steady"
SELECT_ENV = "DSY_CAPS_POINTS"
POINT_NAMES = ("alone", "approach", "cap", "together")
# The grants the reserve gives the lowest class are 1 in 5. The band around it is what one
# measurement window of a few hundred grants can tell apart from a class that gets none or
# crowds the standard class out.
RESERVE_SHARE = 0.2
RESERVE_BAND = (0.15, 0.35)
SCRAPE_SETTLE_S = 30
SAMPLE_S = 15
CLASSES = ("standard", "bulk")


def selection(value: str | None) -> frozenset[str]:
    """The points a run was asked for in `DSY_CAPS_POINTS` (comma separated), all of them when
    unset. A name that is no point is an error, so a typo does not silently skip a step."""
    if not value:
        return frozenset(POINT_NAMES)
    wanted = frozenset(n.strip() for n in value.split(",") if n.strip())
    unknown = wanted - set(POINT_NAMES)
    if unknown:
        raise StepFailed(f"{SELECT_ENV} names {sorted(unknown)}, the points are {POINT_NAMES}")
    return wanted


def gauge_series(key: str) -> list[Series]:
    return [
        Series(f"{key}_live_jobs", "jobs", "sum(dsy_admission_live_jobs)"),
        Series(f"{key}_cap_global_jobs", "jobs", 'max(dsy_admission_cap_jobs{scope="global"})'),
        Series(f"{key}_open_jobs", "jobs", "max(dsy_admission_open_jobs)"),
        Series(f"{key}_cap_open_jobs", "jobs", 'max(dsy_admission_cap_jobs{scope="open"})'),
        Series(f"{key}_paused_jobs", "jobs", "sum(dsy_admission_paused_jobs)"),
    ]


def _gain(live: Live, expr: str, start: float, end: float, by: str) -> list[dict]:
    """The gain of a counter or histogram series between `start` and `end`. A series first seen
    inside the window counts from zero, which `increase` alone drops."""
    at_end = f"sum by ({by})({expr} @ {end:.0f})"
    at_start = f"sum by ({by})({expr} @ {start:.0f})"
    return live.instant(f"({at_end} - {at_start}) or {at_end}")


def admission_reads(
    live: Live, fetch: Callable[[str, float, float, int], list[dict]], key: str, start, end
) -> dict[str, Any]:
    """Admission's gauges over the window, and from its counters the grants per class and the
    admission wait per class."""
    gauges: dict[str, Any] = {}
    for s in gauge_series(key):
        try:
            gauges[s.name] = {
                "unit": s.unit,
                "query": s.query,
                "answer": fetch(s.query, start, end, SAMPLE_S),
            }
        except Exception as error:
            gauges[s.name] = {"unit": s.unit, "query": s.query, "error": str(error)}
    grants = {
        i["metric"].get("priority_class", ""): float(i["value"][1])
        for i in _gain(live, "dsy_admission_admitted_total", start, end, "priority_class")
    }
    wait = {
        part: {
            "answer": _gain(
                live,
                f"dsy_admission_wait_seconds_{part}",
                start,
                end,
                "le,priority_class" if part == "bucket" else "priority_class",
            )
        }
        for part in ("bucket", "sum")
    }
    return {"gauges": gauges, "grants": grants, "wait": wait}


def run_step(
    live: Live, fetch, scenario: Scenario, run_id: str, key: str, tenant: str
) -> dict[str, Any]:
    """One scenario as a step with admission's reads of its window. A step the load tool could
    not end clean is kept as a failed step, so the report that follows is a failure report."""
    try:
        step = step_raw(live, fetch, scenario, run_id, key, histograms=False)
    except StepFailed as error:
        return {"key": key, "tenant": tenant, "failed": str(error)}
    live.sleep(SCRAPE_SETTLE_S)
    start, end = step["window"]
    step["tenant"] = tenant
    step["admission"] = admission_reads(live, fetch, key, start, live.now())
    return step


def _in_turn(*jobs: Callable[[], dict]) -> list[dict]:
    results: list[dict | None] = [None] * len(jobs)

    def go(i: int) -> None:
        results[i] = jobs[i]()

    threads = [threading.Thread(target=go, args=(i,)) for i in range(len(jobs))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return [r for r in results if r is not None]


def sweep_caps(
    ctx: Context,
    live: Live,
    fetch: Callable[[str, float, float, int], list[dict]],
    presets: Path = PRESETS,
    env: Mapping[str, str] | None = None,
) -> dict:
    """The quiet tenant alone, the flooding tenant at a quarter of the global cap and at it, then
    both tenants together with the flood above its quota. A point that was not selected is
    recorded as not run with the variable that excluded it."""
    chosen = selection((os.environ if env is None else env).get(SELECT_ENV))
    stamp = ctx.data_dir.name.removeprefix("caps-")
    flood, flood_points = load_points(FLOOD, presets)
    steady, steady_points = load_points(STEADY, presets)
    flood_by = {p.name: p for p in flood_points}
    steady_by = {p.name: p for p in steady_points}
    steps: list[dict] = []
    not_run = [
        {"point": n, "reason": f"not in {SELECT_ENV}"} for n in POINT_NAMES if n not in chosen
    ]

    def flood_step(name: str) -> Callable[[], dict]:
        return lambda: run_step(
            live,
            fetch,
            matrix.derive(flood, flood_by[name]),
            f"cap-{stamp}-flood-{name}",
            f"flood_{name}",
            "flood",
        )

    def steady_step(name: str) -> Callable[[], dict]:
        return lambda: run_step(
            live,
            fetch,
            matrix.derive(steady, steady_by[name]),
            f"cap-{stamp}-steady-{name}",
            f"steady_{name}",
            "steady",
        )

    if "alone" in chosen:
        steps += _in_turn(steady_step("alone"))
    for name in ("approach", "cap"):
        if name in chosen:
            steps += _in_turn(flood_step(name))
    if "together" in chosen:
        steps += _in_turn(flood_step("together"), steady_step("contended"))
    return {"steps": steps, "not_run": not_run, "selected": sorted(chosen)}


def _values(entry: dict) -> list[float]:
    if "answer" not in entry or len(entry["answer"]) != 1:
        return []
    return [float(v) for _, v in entry["answer"][0]["values"] if v not in ("NaN", "+Inf", "-Inf")]


def caps_state(step: dict) -> dict[str, float | None]:
    """The highest live and open job counts a step saw and the caps beside them, None where the
    gauge was not read."""
    gauges = step.get("admission", {}).get("gauges", {})
    key = step["key"]

    def top(name: str, pick: Callable[[list[float]], float]) -> float | None:
        values = _values(gauges.get(f"{key}_{name}", {}))
        return pick(values) if values else None

    return {
        "live_max": top("live_jobs", max),
        "cap_global": top("cap_global_jobs", max),
        "open_max": top("open_jobs", max),
        "cap_open": top("cap_open_jobs", max),
    }


def caps_hold(raw: dict) -> bool:
    """True when every step's gauges were read and the live jobs never exceeded the global cap
    nor the open jobs the open cap. Gauges that were not read hold nothing."""
    read = [caps_state(s) for s in raw["steps"] if "failed" not in s]
    if not read:
        return False
    for state in read:
        if None in state.values():
            return False
        if state["live_max"] > state["cap_global"] or state["open_max"] > state["cap_open"]:
            return False
    return True


def bulk_share(grants: Mapping[str, float]) -> float | None:
    total = sum(grants.get(c, 0.0) for c in CLASSES)
    return grants.get("bulk", 0.0) / total if total > 0 else None


def reserve_verdict(share: float | None) -> str:
    low, high = RESERVE_BAND
    if share is None:
        return "not read: admission granted no job in the window"
    if share < low:
        return f"not held: the bulk class got {share:.0%} of the grants, below {low:.0%}"
    if share > high:
        return f"not held: the bulk class got {share:.0%} of the grants, above {high:.0%}"
    return (
        f"held: the bulk class got {share:.0%} of the grants, the reserve being {RESERVE_SHARE:.0%}"
    )


def _step(raw: dict, key: str) -> dict | None:
    return next((s for s in raw["steps"] if s["key"] == key and "failed" not in s), None)


def _achieved(step: dict) -> float:
    ledger = step["ledger"]
    return achieved_rate(ledger["accepted_at"], ledger["terminal_at"])


def suggestions(raw: dict) -> list[str]:
    """What the numbers argue for changing in a value PR, derived from the steps and not asserted
    from the caps. None is made here."""
    out = []
    approach, cap = _step(raw, "flood_approach"), _step(raw, "flood_cap")
    if approach and cap:
        low, high = _achieved(approach), _achieved(cap)
        live_a, live_c = caps_state(approach)["live_max"], caps_state(cap)["live_max"]
        if low > 0 and high < low * 1.05 and live_a is not None and live_c is not None:
            out.append(
                f"Throughput did not rise from {live_a:.0f} to {live_c:.0f} live jobs "
                f"({low:.3f} to {high:.3f} jobs/s), so the live jobs above {live_a:.0f} added "
                "waiting and no work: a lower `caps.global` would hold the same rate."
            )
    together = _step(raw, "flood_together")
    if together:
        state = caps_state(together)
        if state["live_max"] is not None and state["cap_global"] is not None:
            if state["live_max"] >= state["cap_global"]:
                out.append(
                    f"The global cap of {state['cap_global']:.0f} was reached with the flood above "
                    "its quota, so the cap and the flood quota are what held the admissions back."
                )
    return out


def verdicts(raw: dict) -> dict[str, Any]:
    contended = _step(raw, "steady_contended")
    alone = _step(raw, "steady_alone")
    share = None
    if contended:
        share = bulk_share(contended["admission"]["grants"])
    served = None
    if contended:
        ledger = contended["ledger"]
        served = ledger["succeeded"] == ledger["jobs"]
    return {
        "bulk_share": share,
        "reserve": reserve_verdict(share) if contended else "not run",
        "quiet_tenant_served": served,
        "alone": alone is not None,
        "suggestions": suggestions(raw),
    }


def measure_caps(raw: dict) -> list[Measurement]:
    out: list[Measurement] = []
    for step in raw["steps"]:
        if "failed" in step:
            continue
        key = step["key"]
        window = Window(*step["window"], warmup_s=0)
        out.append(
            scalar(
                f"{key}_achieved_jobs_per_s",
                "jobs/s",
                _achieved(step),
                "ledger: jobs ended per second from the first acceptance to the last end",
            )
        )
        series, _ = _series_measurements(step, window)
        out.extend(series)
        gauges, _ = _series_measurements({"series": step["admission"]["gauges"]}, window)
        out.extend(gauges)
        for cls in CLASSES:
            found = class_wait(key, cls, step["admission"]["wait"])
            if found is not None:
                out.append(found)
    share = verdicts(raw)["bulk_share"]
    if share is not None:
        out.append(
            scalar(
                "together_bulk_grant_share",
                "ratio",
                share,
                "dsy_admission_admitted_total: bulk grants over bulk and standard grants in the "
                "window of the contended steady step",
            )
        )
    return out


def class_wait(key: str, cls: str, wait: dict) -> Measurement | None:
    """The admission wait of one priority class from its bucket and sum gains."""
    buckets = [
        (float(i["metric"]["le"]), float(i["value"][1]))
        for i in wait["bucket"]["answer"]
        if i["metric"].get("priority_class") == cls
    ]
    total = [
        float(i["value"][1])
        for i in wait["sum"]["answer"]
        if i["metric"].get("priority_class") == cls
    ]
    if not buckets or not total:
        return None
    return histogram_measurement(
        f"{key}_admission_wait_s_{cls}",
        "s",
        buckets,
        total[0],
        f"dsy_admission_wait_seconds gain over the step's window, priority_class {cls}",
    )


def invariants(raw: dict) -> Invariants:
    steps = raw["steps"]
    lost = any("failed" in s or s["ledger"]["succeeded"] < s["ledger"]["jobs"] for s in steps)
    doubled = any("failed" not in s and s["ledger"]["duplicates"] for s in steps)
    return Invariants(no_job_lost=not lost, no_job_doubled=not doubled, caps_hold=caps_hold(raw))


def detail(report: Report, raw: dict) -> list[str]:
    by_name = {m.name: m for m in report.measurements}
    lines = [
        "## Steps",
        "",
        "| step | tenant | jobs | jobs/s | live max | global cap | wait p50 / p99 standard (s) "
        "| wait p50 / p99 bulk (s) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for step in raw["steps"]:
        if "failed" in step:
            lines.append(f"| {step['key']} | {step['tenant']} | failed: {step['failed']} |||||| |")
            continue
        key, state = step["key"], caps_state(step)

        def wait(cls: str, key: str = key) -> str:
            m = by_name.get(f"{key}_admission_wait_s_{cls}")
            return f"{m.p50:.4g} / {m.p99:.4g}" if m else "n/a"

        live_max = "n/a" if state["live_max"] is None else f"{state['live_max']:.0f}"
        cap = "n/a" if state["cap_global"] is None else f"{state['cap_global']:.0f}"
        lines.append(
            f"| {key} | {step['tenant']} | {step['ledger']['jobs']} "
            f"| {by_name[f'{key}_achieved_jobs_per_s'].p50:.3f} | {live_max} | {cap} "
            f"| {wait('standard')} | {wait('bulk')} |"
        )
    found = verdicts(raw)
    lines += [
        "",
        "## Reserve and tenant order",
        "",
        f"- Reserve (1 grant in {round(1 / RESERVE_SHARE)} to the lowest waiting class): "
        f"{found['reserve']}.",
        "- The quiet tenant's jobs all succeeded while the flood waited: "
        + {True: "yes", False: "no", None: "not run"}[found["quiet_tenant_served"]]
        + ".",
        f"- The reserve band is {RESERVE_BAND[0]:.0%} to {RESERVE_BAND[1]:.0%} of the grants.",
        "- Tenant round-robin inside one class is not measured: the soak tenants flood and steady "
        "are in different classes, so no tenant competes with another of its own class.",
        "",
        "## Caps and quotas the numbers argue for changing",
        "",
        "Input to a value PR of the tenancy profile; none is made here.",
        "",
    ]
    lines += [f"- {s}" for s in found["suggestions"]] or ["- None."]
    lines += [
        "",
        "The class cap of `long` jobs (100) is not measured: a long job holds its slot for hours, "
        "so loading that cap belongs to the soak.",
    ]
    for n in raw["not_run"]:
        lines += ["", f"Not run: `{n['point']}`, {n['reason']}."]
    return lines


PROFILES["caps"] = Profile(
    presets=(FLOOD, STEADY),
    slots={"compile": 1, "simulate": 1},
    invariants=invariants,
    detail=detail,
)
