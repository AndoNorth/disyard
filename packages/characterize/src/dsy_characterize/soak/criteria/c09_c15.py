"""C9 to C15 over the evidence of a soak run, in the shape of `c01_c08`.

The recovery bound of a disruption and the resume bound of the pause are derived from the catalogue
entry of `contracts/scenario` by the formula of `dsy_faults.bounds`, so no bound is typed here.
"""

import re
from functools import cache
from pathlib import Path

import yaml
from dsy_faults.bounds import bound_s
from dsy_faults.scenario import Catalogue, Entry

from .bounds import README, bound
from .c01_c08 import Outcome, _outcome, c7

CATALOGUE = Path(__file__).resolve().parents[6] / "contracts/scenario/catalogue.yaml"
PAUSE_ENTRY = "ckpt_pause_resume"
ALERT_NAME = re.compile(r"\bDsy[A-Za-z]+\b")
# A sentence that names an alert and hedges on it describes a reading, not a promise that it fires.
HEDGES = ("whether", " if ")
PAGE_SEVERITY = "critical"
WATCHDOG = "DsyWatchdog"
VOLUME_LIMIT = int(re.search(r"none over (\d+) percent", README.read_text())[1]) / 100


@cache
def catalogue() -> dict[str, Entry]:
    document = yaml.safe_load(CATALOGUE.read_text())
    return {e.id: e for e in Catalogue.model_validate(document).entries}


def expected_alerts(entry: Entry) -> tuple[set[str], set[str]]:
    """The alerts a catalogue entry requires, and those it allows (the required ones and those it
    names under a hedge)."""
    required, allowed = set(), set()
    for sentence in entry.expected:
        names = set(ALERT_NAME.findall(sentence))
        allowed |= names
        if not any(h in f" {sentence} " for h in HEDGES):
            required |= names
    return required, allowed


def recovery_bound_s(scenario: str, entries: dict[str, Entry]) -> float:
    return bound_s(entries[scenario])[0]


def _recovery(disruption: dict, evidence: dict, limit_s: float) -> tuple[float, bool]:
    """Seconds from the start of the disruption until its affected jobs progress and the backlog age
    is back under the C8 bound, and whether that happened before the run ended.

    An unrecovered disruption counts the seconds it was still unrecovered at the end of the run."""
    progressed = disruption["progress_at_s"]
    if progressed is None:
        return evidence["run"]["end_s"] - disruption["at_s"], False
    for t, age in evidence["backlog_age"]:
        if t >= max(disruption["at_s"], progressed) and age < limit_s:
            return t - disruption["at_s"], True
    return evidence["run"]["end_s"] - disruption["at_s"], False


def c9(evidence: dict, entries: dict[str, Entry] | None = None) -> Outcome:
    """The worst recovery over the bound of its catalogue entry, across the disruptions."""
    entries = entries or catalogue()
    threshold = bound("C8")
    ratios, detail, unrecovered = [], [], False
    for disruption in evidence["timetable"]:
        limit = recovery_bound_s(disruption["scenario"], entries)
        seconds, recovered = _recovery(disruption, evidence, threshold)
        unrecovered |= not recovered
        ratios.append(seconds / limit)
        label = "" if recovered else " (not recovered by the end of the run)"
        detail.append(
            f"{disruption['scenario']} at {disruption['at_s']}: {seconds:g} s of {limit:g} s{label}"
        )
    return _outcome(
        "C9",
        round(max(ratios, default=0.0), 4),
        "the timetable, the catalogue bound of each entry and approximate_backlog_age_seconds",
        detail,
        failed=unrecovered or max(ratios, default=0.0) > bound("C9"),
    )


def c10(evidence: dict, entries: dict[str, Entry] | None = None) -> Outcome:
    """Expected alerts missing, pages that no disruption allows, and watchdog samples missing.

    A page is an alert of severity `critical`. One is expected when it starts inside the window of a
    disruption whose catalogue entry names it, from the start of the disruption to the end of its
    recovery bound."""
    entries = entries or catalogue()
    history = evidence["alerts"]
    detail, missing, unexpected = [], 0, 0
    allowed_by_window = []
    for disruption in evidence["timetable"]:
        entry = entries[disruption["scenario"]]
        required, allowed = expected_alerts(entry)
        window = (disruption["at_s"], disruption["ends_at_s"] + recovery_bound_s(entry.id, entries))
        allowed_by_window.append((window, allowed))
        for name in sorted(required):
            fired = any(
                a["name"] == name and window[0] <= a["start_s"] <= window[1] for a in history
            )
            if not fired:
                missing += 1
                detail.append(f"missing {name} for {entry.id} at {disruption['at_s']}")
    for alert in history:
        if alert["severity"] != PAGE_SEVERITY or alert["name"] == WATCHDOG:
            continue
        if not any(
            lo <= alert["start_s"] <= hi and alert["name"] in allowed
            for (lo, hi), allowed in allowed_by_window
        ):
            unexpected += 1
            detail.append(f"unexpected page {alert['name']} at {alert['start_s']}")
    watchdog = evidence["watchdog"]
    gaps = _watchdog_gaps(watchdog, evidence["run"])
    detail += [f"{WATCHDOG} {g}" for g in gaps]
    return _outcome(
        "C10",
        missing + unexpected + len(gaps),
        "the alert history of Prometheus against the catalogue and the timetable",
        detail,
    )


def _watchdog_gaps(watchdog: dict, run: dict) -> list[str]:
    """Where the watchdog series is absent: a sample of 0, or no sample for over twice its step,
    from the start of the run to its end."""
    step = watchdog["step_s"]
    gaps = []
    previous = run["start_s"]
    for t, value in [*watchdog["samples"], [run["end_s"], 1]]:
        if t - previous > 2 * step:
            gaps.append(f"absent from {previous:g} to {t:g}")
        if value == 0:
            gaps.append(f"read 0 at {t:g}")
        previous = t
    return gaps


def c11(evidence: dict) -> Outcome:
    """Scrape availability over the run, failed also by any store volume over its limit."""
    samples = [v for series in evidence["up"].values() for _, v in series]
    availability = sum(samples) / len(samples)
    full = [
        f"{name} {peak:.0%}"
        for name, series in evidence["volumes"].items()
        if (peak := max(v for _, v in series)) > VOLUME_LIMIT
    ]
    worst = min(
        evidence["up"], key=lambda t: sum(v for _, v in evidence["up"][t]) / len(evidence["up"][t])
    )
    detail = [
        f"lowest availability {worst}",
        *[f"volume over {VOLUME_LIMIT:.0%}: {f}" for f in full],
    ]
    return _outcome(
        "C11",
        round(availability, 4),
        "Prometheus up and the volume gauges of the stores",
        detail,
        failed=availability < bound("C11") or bool(full),
    )


def _rate(counter: list[list[float]], start_s: float, end_s: float) -> float:
    """Completions per second between the first sample from start_s and the last up to end_s."""
    inside = [(t, v) for t, v in counter if start_s <= t <= end_s]
    (t0, v0), (t1, v1) = inside[0], inside[-1]
    return (v1 - v0) / (t1 - t0)


def c12(evidence: dict) -> Outcome:
    """The completion rate of the last 24 h over the early steady rate. The database growth of the
    same two windows is reported beside it and never excuses a low ratio."""
    early = evidence["early_window"]
    end = evidence["run"]["end_s"]
    early_rate = _rate(evidence["completed"], early["start_s"], early["end_s"])
    late_rate = _rate(evidence["completed"], end - evidence["late_window_s"], end)
    growth = evidence["database_bytes"]
    drift = {
        "early": _rate(growth, early["start_s"], early["end_s"]) * 3600,
        "late": _rate(growth, end - evidence["late_window_s"], end) * 3600,
    }
    # No completion in the early window leaves nothing to hold the last day against, which is a
    # failed criterion and not a division: the load never reached steady state.
    ratio = round(late_rate / early_rate, 4) if early_rate > 0 else 0.0
    detail = [
        f"early {early_rate * 3600:.1f} jobs per hour, late {late_rate * 3600:.1f} jobs per hour",
        f"database growth early {drift['early']:.0f} B per hour, "
        f"late {drift['late']:.0f} B per hour",
    ]
    return _outcome(
        "C12",
        ratio,
        "the completion counter of the ledger and the database size series",
        detail,
        failed=early_rate <= 0 or ratio < bound("C12"),
    )


def c13(evidence: dict) -> Outcome:
    """The worst progress lost to a crash over the interval plus one heartbeat period, across the
    disrupted long jobs, failed also by a job that does not finish or finishes with another digest.

    The loss is the time from the store taking the checkpoint the next attempt resumed from to the
    disruption, and from the start of the task when that attempt had none. The platform holds the
    newest checkpoint in the heartbeat, so the checkpoints of the index, written at segment ends,
    say nothing of what a crash loses. A checkpoint stored after the last delivered heartbeat is
    lost with the crash, which is why the heartbeat period is added."""
    limit = evidence["interval_s"] + evidence["heartbeat_s"]
    ratios, detail, broken = [], [], False
    for job in evidence["jobs"]:
        resumed = job["resumed_from"]
        kept_from = job["started_at_s"] if resumed is None else resumed["stored_at_s"]
        loss = max(0, job["disrupted_at_s"] - kept_from)
        ratios.append(loss / limit)
        right = job["status"] == "succeeded" and job["digest"] == job["expected_digest"]
        broken |= not right
        detail.append(
            f"{job['job_id']} lost {loss:g} s"
            + ("" if right else f", {job['status']} with digest {job['digest']}")
        )
    worst = round(max(ratios, default=0.0), 4)
    return _outcome(
        "C13",
        worst,
        "the checkpoint the next attempt of each disrupted job resumed from, its stored time and "
        "the status of the job",
        detail,
        failed=broken or worst > bound("C13"),
    )


def c14(evidence: dict, entries: dict[str, Entry] | None = None) -> Outcome:
    """The resume delay of the deliberate pause over its catalogue bound, failed also when the slot
    was not released before the resume, a job of the class went ahead of it, or a cap broke."""
    entries = entries or catalogue()
    pause = evidence["pause"]
    limit = bound_s(entries[PAUSE_ENTRY])[0]
    delay = pause["resumed_at_s"] - pause["resume_requested_at_s"]
    released = (
        pause["slot_released_at_s"] is not None
        and pause["slot_released_at_s"] <= pause["resume_requested_at_s"]
    )
    caps = c7(evidence["caps"])
    detail = [f"resumed after {delay:g} s of {limit:g} s"]
    if not released:
        detail.append("the slot was not released before the resume request")
    detail += [f"{j} went ahead of the resume in its class" for j in pause["admitted_ahead"]]
    detail += [f"cap breach {d}" for d in caps.detail if d.startswith("t=")]
    return _outcome(
        "C14",
        round(delay / limit, 4),
        "the live-jobs gauge, the ledger and the status of the paused job",
        detail,
        failed=delay / limit > bound("C14")
        or not released
        or bool(pause["admitted_ahead"])
        or caps.verdict == "fail",
    )


def c15(evidence: dict) -> Outcome:
    """The builds of the most built compile key over the compile slots, failed also by any cached
    wasm that failed its hash check."""
    slots = evidence["slots"]
    builds = evidence["builds"]
    key, most = max(builds.items(), key=lambda item: item[1], default=("", 0))
    detail = [f"{key} built {most} times with {slots} slots"] if most else []
    detail.append(f"hash check failures {evidence['hash_failures']}")
    return _outcome(
        "C15",
        round(most / slots, 4),
        "the compile claims, the compile slots of the header and the hash checks",
        detail,
        failed=most / slots > bound("C15") or evidence["hash_failures"] > 0,
    )


CRITERIA = {"C9": c9, "C10": c10, "C11": c11, "C12": c12, "C13": c13, "C14": c14, "C15": c15}


def compute(evidence: dict) -> dict[str, Outcome]:
    return {name: fn(evidence[name]) for name, fn in CRITERIA.items()}
