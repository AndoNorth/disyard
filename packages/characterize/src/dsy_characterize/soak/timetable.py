"""The soak's disruption timetable: which catalogue scenarios disturb the run, when, and how each
one is run through a `Cluster` and marked on the dashboards.

A timetable is a pure function of the seed and the run length, so a run can be repeated and C6, C9
and C4 can read what the timetable explains. The file it writes is validated by
`contracts/baseline/check.sh --as timetable`.
"""

import json
import random
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from dsy_faults.bounds import REPO_ROOT, bound_s
from dsy_faults.cluster import Cluster, Observation, Pod, State
from dsy_faults.errors import FaultsError
from dsy_faults.runner import Stop, catalogue, run_one
from dsy_faults.scenario import Entry

SCHEMA = "urn:dsy:schema:baseline:timetable:1.0"
HOUR_S = 3600
SPACING_S = 6 * HOUR_S
# A full run keeps its first and last hour clear, a rehearsal this share of its length at each end.
REHEARSAL_EDGE = 0.10
REHEARSAL_SPACING = 0.25
# The max-load window of the 72 h run is hours 40 to 46, kept in proportion for any other length.
MAX_LOAD_START_S = 40 * HOUR_S
MAX_LOAD_END_S = 46 * HOUR_S
FULL_RUN_S = 72 * HOUR_S
# A run shorter than this is a shakedown and holds one disruption, in the middle.
SHAKEDOWN_BELOW_S = HOUR_S
# The 60 h job starts inside the first hour and ends near hour 61.
LONG_JOB_START_S = HOUR_S
LONG_JOB_END_S = 61 * HOUR_S
# A disruption moves at most this share of the spacing from its slot, so they stay about 6 h apart.
JITTER = 1 / 6
POISON_EVERY_S = 24 * HOUR_S

DISRUPTIONS = (
    "worker_crash_hard",
    "scheduler_restart",
    "broker_restart",
    "engine_temporal_long",
    "engine_appdb_long",
    "engine_tempdb_long",
    "node_loss",
    "rollout_pool_worker",
    "rollout_workflow_worker",
)
# The package index outage is offered only where the mirror runs on the preset.
MIRROR_DISRUPTION = "compile_mirror_down"
CATALOGUE_FILE = REPO_ROOT / "contracts/scenario/catalogue.yaml"


@dataclass(frozen=True)
class Item:
    at_s: int
    scenario: str
    seed: int
    ends_at_s: int


@dataclass(frozen=True)
class Timetable:
    length_s: int
    rehearsal: bool
    max_load_window: tuple[int, int] | None
    entries: tuple[Item, ...]

    def as_document(self) -> dict:
        window = self.max_load_window
        return {
            "schema": SCHEMA,
            "run": {
                "length_s": self.length_s,
                "rehearsal": self.rehearsal,
                "max_load_window": None
                if window is None
                else {"start_s": window[0], "end_s": window[1]},
            },
            "entries": [
                {"at_s": e.at_s, "scenario": e.scenario, "seed": e.seed, "ends_at_s": e.ends_at_s}
                for e in self.entries
            ],
        }

    def write(self, path: Path) -> None:
        path.write_text(json.dumps(self.as_document(), indent=2) + "\n")

    def disruptions(self) -> list[Item]:
        return [e for e in self.entries if not is_poison(e.scenario)]

    def poison(self) -> list[Item]:
        return [e for e in self.entries if is_poison(e.scenario)]


def is_poison(scenario: str) -> bool:
    return scenario.startswith("poison_")


def edge_s(length_s: int, rehearsal: bool) -> int:
    return round(length_s * REHEARSAL_EDGE) if rehearsal else HOUR_S


def max_load_window(length_s: int) -> tuple[int, int]:
    return (
        round(length_s * MAX_LOAD_START_S / FULL_RUN_S),
        round(length_s * MAX_LOAD_END_S / FULL_RUN_S),
    )


def long_job_window(length_s: int) -> tuple[int, int]:
    """The span in which the 60 h job runs, so a test can read how many disruptions it lives
    through."""
    return LONG_JOB_START_S, min(LONG_JOB_END_S, length_s)


def _bounds(entries: list[Entry], ids: tuple[str, ...]) -> dict[str, int]:
    by_id = {e.id: e for e in entries}
    return {i: round(bound_s(by_id[i])[0]) for i in ids}


def _poison_ids(entries: list[Entry]) -> tuple[str, ...]:
    """The poison scenarios whose message is dead-lettered, the ones C4 subtracts."""
    return tuple(
        e.id for e in entries if is_poison(e.id) and any("dead-letter" in x for x in e.expected)
    )


def _place(
    slot_s: int,
    jitter_s: int,
    duration_s: int,
    low_s: int,
    high_s: int,
    window: tuple[int, int],
    free_after_s: int,
) -> int | None:
    """The start of an interval of `duration_s` near its slot that lies inside [low, high], clear
    of the max-load window and not before `free_after_s`, or None when none does."""
    start = slot_s + jitter_s
    if start < window[1] and start + duration_s > window[0]:
        start = window[0] - duration_s if slot_s <= (window[0] + window[1]) // 2 else window[1]
    start = max(start, low_s, free_after_s)
    if start + duration_s > window[0] and start < window[1]:
        start = window[1]
    if start + duration_s > high_s:
        return None
    return start


def generate(
    seed: int,
    length_s: int = FULL_RUN_S,
    rehearsal: bool = False,
    mirror: bool = False,
    entries: list[Entry] | None = None,
) -> Timetable:
    """Disruptions about every 6 h (a quarter of the run for a rehearsal), none in the excluded
    windows, none overlapping and none in the max-load window, each with its own seed, and the
    poison messages that C4 subtracts.

    `mirror` offers the package index outage, which only runs where the preset deploys the mirror.
    """
    rng = random.Random(seed)
    catalogue_entries = entries if entries is not None else catalogue()
    ids = (*DISRUPTIONS, *((MIRROR_DISRUPTION,) if mirror else ()))
    duration = _bounds(catalogue_entries, ids)
    poison_ids = _poison_ids(catalogue_entries)
    poison_duration = _bounds(catalogue_entries, poison_ids)
    edge = edge_s(length_s, rehearsal)
    window = max_load_window(length_s)
    low, high = edge, length_s - edge

    spacing = round(length_s * REHEARSAL_SPACING) if rehearsal else SPACING_S
    if rehearsal and length_s < SHAKEDOWN_BELOW_S:
        slots = [length_s // 2]
    else:
        slots = list(range(spacing, high - min(duration.values()) + 1, spacing))
    reach = round(spacing * JITTER)

    items: list[Item] = []
    clear_at = low
    for slot in slots:
        scenario = rng.choice(ids)
        jitter = 0 if rehearsal else rng.randint(-reach, reach)
        child_seed = rng.randrange(2**31)
        start = _place(slot, jitter, duration[scenario], low, high, window, clear_at)
        if start is None:
            continue
        items.append(Item(start, scenario, child_seed, start + duration[scenario]))
        clear_at = start + duration[scenario]

    if poison_ids and not (rehearsal and length_s < SHAKEDOWN_BELOW_S):
        count = max(1, round(length_s / POISON_EVERY_S))
        step = (high - low) // count
        for n in range(count):
            scenario = rng.choice(poison_ids)
            start = _place(
                low + step * n + step // 2, 0, poison_duration[scenario], low, high, window, low
            )
            if start is None:
                continue
            seed_of = rng.randrange(2**31)
            new = Item(start, scenario, seed_of, start + poison_duration[scenario])
            if all(new.at_s >= o.ends_at_s or o.at_s >= new.ends_at_s for o in items):
                items.append(new)

    return Timetable(length_s, rehearsal, window, tuple(sorted(items, key=lambda e: e.at_s)))


Injector = Callable[[Cluster, Entry, int], None]


SIMULATE = "app.kubernetes.io/name=simulate-worker"
Pods = Callable[[str], list[Pod]]


def hard_kill_simulate_worker(pods: Pods) -> Injector:
    """Force deletes the simulate pool worker pod and waits, within three times the entry's bound,
    for a pod that is new and Running. `pods` reads the pods of a label selector."""

    def inject(cluster: Cluster, entry: Entry, seed: int) -> None:
        gone = {p.uid for p in cluster.delete_pod(SIMULATE, 0)}

        def probe() -> Observation:
            fresh = [p for p in pods(SIMULATE) if p.phase == "Running" and p.uid not in gone]
            return Observation(bool(fresh), f"{len(fresh)} new simulate pods Running")

        cluster.wait_for(
            State("a replacement simulate pod is Running", probe), 3 * bound_s(entry)[0]
        )

    return inject


def cluster_injectors(pods: Pods) -> dict[str, Injector]:
    """The disruptions a `Cluster` alone can run. The rest are run through the failure catalogue by
    `catalogue_injectors`."""
    return {"worker_crash_hard": hard_kill_simulate_worker(pods)}


class NotReachable(FaultsError):
    """The scenario ran and found nothing to disturb, so no fault was injected."""


class _Unmarked:
    """The soak marks each disruption on the dashboards itself, so the catalogue runner's own marks
    would double each one."""

    def post(self, *_args, **_kwargs) -> None:
        pass

    def run(self, *_args, **_kwargs) -> None:
        pass


def catalogue_injector(directory: Path) -> Injector:
    """Runs the entry's own test of the failure catalogue, as `just failures -k <id>` does, and
    closes the batches it submitted. The record it writes lands under `directory`, and a verdict
    other than `pass`, or a job left open, is a failed injection."""

    def inject(cluster: Cluster, entry: Entry, seed: int) -> None:
        verdict, closed = run_one(entry, directory, _Unmarked(), Stop())  # type: ignore[arg-type]
        if verdict == "not_reachable":
            raise NotReachable(f"{entry.id} found nothing to disturb")
        if verdict != "pass" or not closed:
            raise FaultsError(f"{entry.id}: verdict {verdict}, batches closed: {closed}")

    return inject


def catalogue_injectors(directory: Path, entries: list[Entry] | None = None) -> dict[str, Injector]:
    """An injector for every scenario the timetable can plan, other than the ones `Cluster` runs."""
    wanted = {*DISRUPTIONS, MIRROR_DISRUPTION, *_poison_ids(entries or catalogue())}
    own = cluster_injectors(lambda _selector: [])
    return {i: catalogue_injector(directory) for i in sorted(wanted) if i not in own}


@dataclass(frozen=True)
class Verdict:
    scenario: str
    at_s: int
    verdict: str


def run_timetable(
    timetable: Timetable,
    cluster: Cluster,
    injectors: Mapping[str, Injector],
    entries: list[Entry] | None = None,
    start: float | None = None,
    now: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Verdict]:
    """The runner's disruption loop: waits for each entry's time, marks its start, runs it and
    marks its id and verdict on the dashboards. An entry with no injector is `not_reachable`, and a
    failed injection is `fail`; neither stops the loop."""
    by_id = {e.id: e for e in (entries if entries is not None else catalogue())}
    began = now() if start is None else start
    verdicts = []
    for item in timetable.entries:
        sleep(max(0.0, began + item.at_s - now()))
        entry = by_id[item.scenario]
        cluster.annotate(f"{item.scenario}: start seed {item.seed}")
        injector = injectors.get(item.scenario)
        if injector is None:
            verdict = "not_reachable"
        else:
            try:
                injector(cluster, entry, item.seed)
                verdict = "pass"
            except NotReachable:
                verdict = "not_reachable"
            except FaultsError:
                verdict = "fail"
        cluster.annotate(f"{item.scenario}: {verdict}")
        verdicts.append(Verdict(item.scenario, item.at_s, verdict))
    return verdicts


def poison_injected(verdicts: list[Verdict]) -> int:
    """The poison messages that were injected, which C4 subtracts from its dead-letter count."""
    return sum(1 for v in verdicts if is_poison(v.scenario) and v.verdict != "not_reachable")
