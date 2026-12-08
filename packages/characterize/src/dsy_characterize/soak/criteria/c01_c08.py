"""C1 to C8 over the evidence of a soak run.

Each criterion is a function from its slice of the exported evidence to an `Outcome`. The evidence
is a JSON document with one key per criterion's data source, which the export of the runner writes
from the ledger, the event rows, the host recompute, the broker, cAdvisor, kube-state-metrics, the
sampled `memory.events` and the admission and placement series.
"""

import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass

from dsy_broker.tenancy import load as load_tenancy

from .bounds import bound

# Every one of these ends a job; a second one for the same job is a second completion.
JOB_TERMINAL = frozenset(
    {"job.succeeded", "job.partial", "job.failed", "job.cancelled", "job.terminated"}
)
TASK_COMMIT = "task.succeeded"
# The catalogue entries whose injection publishes one message that the consumer dead-letters.
POISONING = frozenset({"poison_message", "poison_previous_major", "poison_schema_invalid"})
PROFILE = "soak"


@dataclass(frozen=True)
class Outcome:
    verdict: str
    value: float
    bound: float
    source: str
    detail: tuple[str, ...] = ()


def _outcome(criterion: str, value: float, source: str, detail=(), failed: bool | None = None):
    limit = bound(criterion)
    failed = value > limit if failed is None else failed
    return Outcome("fail" if failed else "pass", value, limit, source, tuple(detail))


def c1(evidence: dict) -> Outcome:
    """Jobs lost or duplicated, named by their ledger key."""
    reconcile = evidence["reconcile"]
    named = [
        f"{item['class']} {item['key']}"
        for item in reconcile["non_clean"]
        if item["class"] in ("lost", "duplicated")
    ]
    counts = reconcile["counts"]
    detail = [*named, f"paused_expected {counts['paused_expected']}"]
    return _outcome(
        "C1",
        counts["lost"] + counts["duplicated"],
        "dsy-load reconcile: lost plus duplicated",
        detail,
    )


def _name(event_type: str) -> str:
    """`dev.dsy.job.succeeded.v1` as `job.succeeded`."""
    return event_type.removeprefix("dev.dsy.").rsplit(".v", 1)[0]


def c2(evidence: dict) -> Outcome:
    """Jobs with a second completion plus tasks with a second committed attempt."""
    rows = {row["event_id"]: row for row in evidence["events"]}.values()
    completions: Counter[str] = Counter()
    attempts: defaultdict[tuple[str, str], set[int]] = defaultdict(set)
    for row in rows:
        kind = _name(row["type"])
        if kind in JOB_TERMINAL:
            completions[row["job_id"]] += 1
        elif kind == TASK_COMMIT:
            attempts[(row["job_id"], row["task_id"])].add(row["attempt"])
    doubled = sorted(job for job, n in completions.items() if n > 1)
    recommitted = sorted(task for task, seen in attempts.items() if len(seen) > 1)
    detail = [f"second completion {job}" for job in doubled]
    detail += [f"second committed attempt {job} {task}" for job, task in recommitted]
    return _outcome(
        "C2",
        len(doubled) + len(recommitted),
        "event rows: jobs with two completions plus tasks with two committed attempts",
        detail,
    )


def c3(evidence: dict) -> Outcome:
    """Digests of a `verify=1` job that differ between the host recompute and the summary."""
    differing = []
    for job in evidence["verify"]:
        want = {d["task"]: d["digest"] for d in job["recomputed"]}
        got = {d["task"]: d["digest"] for d in job["reported"]}
        differing += [
            f"{job['job_id']} {task}"
            for task in sorted(want | got)
            if want.get(task) != got.get(task)
        ]
    return _outcome(
        "C3", len(differing), "host recompute of the verify=1 digests: mismatches", differing
    )


def injected_dead_letters(timetable: list[dict]) -> int:
    return sum(entry["scenario"] in POISONING for entry in timetable)


def c4(evidence: dict) -> Outcome:
    """Dead-letter messages that the timetable did not inject."""
    seen = sum(evidence["dead_letters"].values())
    injected = injected_dead_letters(evidence["timetable"])
    detail = [f"{reason} {n}" for reason, n in sorted(evidence["dead_letters"].items()) if n]
    detail.append(f"injected {injected}")
    return _outcome(
        "C4",
        max(0, seen - injected),
        "dsy_broker_dead_letter_total less the poison entries of the timetable",
        detail,
    )


def _window(series: list[list[float]], start: float, end: float) -> list[float]:
    """The values with a time from start up to, and not including, end."""
    return [v for t, v in series if start <= t < end]


def growth_ratio(evidence: dict) -> tuple[float, str]:
    """The worst late maximum over mid-run median among the long-lived components, with its name.

    The mid-run window is the middle third of the run and the late window its last third."""
    start, end = evidence["run"]["start_s"], evidence["run"]["end_s"]
    third = (end - start) / 3
    worst = (0.0, "")
    for name, parts in evidence["components"].items():
        series = parts["memory_bytes"]
        mid = statistics.median(_window(series, start + third, start + 2 * third))
        late = max(_window(series, start + 2 * third, end + 1))
        worst = max(worst, (late / mid, name))
    return worst


def oom_killed(evidence: dict) -> list[str]:
    return sorted(n for n, parts in evidence["components"].items() if parts["oom_killed"])


def events_max_rises(evidence: dict) -> list[str]:
    """The components whose sampled `memory.events` `max` is higher at the end than at the start."""
    rising = []
    for name, parts in evidence["components"].items():
        series = parts["memory_events_max"]
        if series[-1][1] > series[0][1]:
            rising.append(name)
    return sorted(rising)


def c5(evidence: dict) -> Outcome:
    """Memory growth of the worst long-lived component, failed also by an OOM kill or by a rise of
    its `memory.events` `max`, which an out-of-memory reading alone would miss."""
    ratio, worst = growth_ratio(evidence)
    killed, rising = oom_killed(evidence), events_max_rises(evidence)
    detail = [f"worst {worst}"]
    detail += [f"OOMKilled {n}" for n in killed] + [f"memory.events max rises {n}" for n in rising]
    return _outcome(
        "C5",
        round(ratio, 4),
        "cAdvisor, kube-state-metrics OOMKilled and the sampled memory.events max",
        detail,
        failed=ratio > bound("C5") or bool(killed) or bool(rising),
    )


def c6(evidence: dict) -> Outcome:
    """Restarts and pod UID changes that no disruption of the timetable covers."""
    unexplained = []
    for change in evidence["changes"]:
        covered = any(
            d["at_s"] <= change["t_s"] <= d["ends_at_s"] and change["component"] in d["components"]
            for d in evidence["disruptions"]
        )
        if not covered:
            unexplained.append(f"{change['kind']} {change['component']} at {change['t_s']}")
    return _outcome(
        "C6",
        len(unexplained),
        "kube-state-metrics restarts and pod UIDs against the timetable",
        unexplained,
    )


def c7(evidence: dict) -> Outcome:
    """Samples with live jobs above the global cap or a class cap; paused jobs are a separate
    gauge and are not counted. The tenant caps have no gauge, so they are not read here."""
    class_caps = {k: v.value for k, v in load_tenancy(PROFILE).caps.job_class.items()}
    over = []
    for sample in evidence["samples"]:
        live = sample["live"]
        breaks = [f"{c} {n} over {class_caps[c]}" for c, n in live.items() if n > class_caps[c]]
        if sum(live.values()) > sample["cap_global"]:
            breaks.append(f"global {sum(live.values())} over {sample['cap_global']}")
        if breaks:
            over.append(f"t={sample['t_s']} {', '.join(breaks)}")
    paused = max((sum(s["paused"].values()) for s in evidence["samples"]), default=0)
    return _outcome(
        "C7",
        len(over),
        "dsy_admission_live_jobs against dsy_admission_cap_jobs and the class caps",
        [*over, f"paused at most {paused}"],
    )


def c8(evidence: dict) -> Outcome:
    """The worst of backlog age, admission wait and placement time, at the end of the run and in
    the max-load window."""
    figures = {
        f"{moment} {name}": value
        for moment in ("end", "max_load_window")
        for name, value in evidence[moment].items()
    }
    worst = max(figures, key=figures.get)
    return _outcome(
        "C8",
        figures[worst],
        "approximate_backlog_age_seconds, dsy_admission_wait_seconds, dsy_placement_place_seconds",
        [f"worst {worst}"],
    )


CRITERIA = {"C1": c1, "C2": c2, "C3": c3, "C4": c4, "C5": c5, "C6": c6, "C7": c7, "C8": c8}


def compute(evidence: dict) -> dict[str, Outcome]:
    return {name: fn(evidence[name]) for name, fn in CRITERIA.items()}
