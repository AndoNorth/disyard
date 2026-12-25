"""C1 to C8 over the evidence of a soak run.

Each criterion is a function from its slice of the exported evidence to an `Outcome`. The evidence
is a JSON document with one key per criterion's data source, which the export of the runner writes
from the ledger, the event rows, the host recompute, the broker, cAdvisor, kube-state-metrics, the
sampled `memory.events` and the admission and placement series.
"""

import math
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime

from dsy_broker.tenancy import load as load_tenancy

from .bounds import bound

# Every one of these ends a job; a second one for the same job is a second completion.
JOB_TERMINAL = frozenset(
    {"job.succeeded", "job.partial", "job.failed", "job.cancelled", "job.terminated"}
)
TASK_COMMIT = "task.succeeded"
JOB_RESUME = "job.resumed"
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


def _moment(value: float | str) -> float:
    """An event time as epoch seconds, from the export's epoch or the ISO text of a stored row."""
    if isinstance(value, str):
        return datetime.fromisoformat(value).timestamp()
    return float(value)


def c2(evidence: dict) -> Outcome:
    """Jobs with a second completion plus task commits that no resume separates from the commit
    before them. A resume with a patch runs the changed compile tasks again, so each `job.resumed`
    between two commits of a task allows the second one."""
    rows = {row["event_id"]: row for row in evidence["events"]}.values()
    completions: Counter[str] = Counter()
    commits: defaultdict[tuple[str, str], list[tuple[float, int]]] = defaultdict(list)
    resumes: defaultdict[str, list[float]] = defaultdict(list)
    for row in rows:
        kind = _name(row["type"])
        if kind in JOB_TERMINAL:
            completions[row["job_id"]] += 1
        elif kind == TASK_COMMIT:
            commits[(row["job_id"], row["task_id"])].append(
                (_moment(row["event_time"]), row["attempt"])
            )
        elif kind == JOB_RESUME:
            resumes[row["job_id"]].append(_moment(row["event_time"]))
    doubled = sorted(job for job, n in completions.items() if n > 1)
    recommitted = []
    for (job, task), seen in sorted(commits.items()):
        seen.sort()
        for (before, _), (after, attempt) in zip(seen, seen[1:], strict=False):
            if not any(before < at <= after for at in resumes[job]):
                recommitted.append((job, task, attempt))
    detail = [f"second completion {job}" for job in doubled]
    detail += [f"second committed attempt {job} {task} {a}" for job, task, a in recommitted]
    return _outcome(
        "C2",
        len(doubled) + len(recommitted),
        "event rows: jobs with two completions plus task commits with no resume since the last",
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


def c5(evidence: dict) -> Outcome:
    """Working-set growth of the worst long-lived component, failed also by an OOM kill.

    The sampled `memory.events` `max` counter stays in the evidence and is not judged. It counts
    each time a cgroup reaches its limit and reclaims, which a database or an object store does
    continuously once its page cache fills the limit. The working set leaves out the inactive page
    cache, and on cgroup v2 the kubelet groups a container's OOM kills, so a kill of any of its
    processes ends the container and is read as `OOMKilled`."""
    ratio, worst = growth_ratio(evidence)
    killed = oom_killed(evidence)
    return _outcome(
        "C5",
        round(ratio, 4),
        "cAdvisor working set and the OOMKilled of kube-state-metrics and of the monitor",
        [f"worst {worst}", *(f"OOMKilled {n}" for n in killed)],
        failed=ratio > bound("C5") or bool(killed),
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


# The window's histogram wait is a p99 placed inside a bucket, so its name says so.
WINDOW_FIGURES = {"admission_wait_s": "admission_wait_histogram_p99_s"}


def _percentile(sorted_values: list[float], fraction: float) -> float:
    """Nearest rank: a figure that is a wait some job had, never one placed between two."""
    return sorted_values[max(0, math.ceil(fraction * len(sorted_values)) - 1)]


def window_waits(admissions: dict) -> dict[str, dict]:
    """Per priority class, from the event times of each job accepted before the window ends that
    was admitted after it starts or not yet: the longest wait, p50 and p99 of the jobs admitted in
    the window, and the count and oldest age of the jobs still waiting when it ends."""
    start, end = admissions["start_s"], admissions["end_s"]
    waits: dict[str, list[float]] = defaultdict(list)
    waiting: dict[str, list[float]] = defaultdict(list)
    for job in admissions["jobs"]:
        admitted = job["admitted_s"]
        if admitted is not None and admitted <= end:
            if admitted >= start:
                waits[job["priority_class"]].append(admitted - job["accepted_s"])
        else:
            waiting[job["priority_class"]].append(end - job["accepted_s"])
    return {
        name: {
            "admitted": len(waits[name]),
            "longest_s": max(waits[name], default=None),
            "p50_s": _percentile(sorted(waits[name]), 0.5) if waits[name] else None,
            "p99_s": _percentile(sorted(waits[name]), 0.99) if waits[name] else None,
            "waiting": len(waiting[name]),
            "oldest_waiting_s": max(waiting[name], default=None),
        }
        for name in sorted({*waits, *waiting})
    }


def _waits_line(name: str, w: dict) -> str:
    def seconds(value):
        return "none" if value is None else f"{value:.0f} s"

    return (
        f"max-load window {name}, not judged: {w['admitted']} admitted, longest wait "
        f"{seconds(w['longest_s'])}, p50 {seconds(w['p50_s'])}, p99 {seconds(w['p99_s'])}; "
        f"{w['waiting']} waiting at the window's end, oldest {seconds(w['oldest_waiting_s'])}"
    )


def c8(evidence: dict) -> Outcome:
    """The worst of backlog age, admission wait and placement time at the end of the run. The
    max-load window holds its depth above the global cap on purpose, so its figures are listed in
    the detail and never judged. An export from before the per-job read has no `window_admissions`
    and lists the histogram figures alone."""
    worst = max(evidence["end"], key=evidence["end"].get)
    window = ", ".join(
        f"{WINDOW_FIGURES.get(name, name)} {value:g}"
        for name, value in evidence["max_load_window"].items()
    )
    admissions = evidence.get("window_admissions")
    waits = window_waits(admissions) if admissions else {}
    return _outcome(
        "C8",
        evidence["end"][worst],
        "approximate_backlog_age_seconds, dsy_admission_wait_seconds, dsy_placement_place_seconds",
        [
            f"worst end {worst}",
            f"max-load window, not judged: {window}",
            *(_waits_line(name, w) for name, w in waits.items()),
        ],
    )


CRITERIA = {"C1": c1, "C2": c2, "C3": c3, "C4": c4, "C5": c5, "C6": c6, "C7": c7, "C8": c8}


def compute(evidence: dict) -> dict[str, Outcome]:
    return {name: fn(evidence[name]) for name, fn in CRITERIA.items()}
