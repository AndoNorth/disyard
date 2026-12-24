"""Records the evidence fixtures of C9 to C15: `python tests/soak/fixtures/record_c09_c15.py`.

The timetable entries are the three of the contracts/baseline vector `three-disruptions-in-72-h`.
The series stand in for the Prometheus HTTP API, the ledger and the event rows of a cluster run, and
are marked `shaped` until the exporter of the runner records one.
"""

import json
from pathlib import Path

HERE = Path(__file__).parent
SHAPED = "shaped: series in the shape of the exports, no cluster run recorded yet"
RUN = {"start_s": 0, "end_s": 259200}
DAY = 86400
TIMETABLE = [
    {"at_s": 25200, "scenario": "worker_crash_hard", "seed": 11, "ends_at_s": 25500},
    {"at_s": 47000, "scenario": "scheduler_restart", "seed": 12, "ends_at_s": 47400},
    {"at_s": 70000, "scenario": "engine_temporal_long", "seed": 13, "ends_at_s": 70600},
]


def write(name: str, evidence: dict) -> None:
    document = {"provenance": SHAPED, "evidence": evidence}
    (HERE / f"{name}.json").write_text(json.dumps(document, indent=2, sort_keys=True) + "\n")


def record_c9() -> None:
    progress = [25260, 47020, 70100]
    backlog = [
        [25200, 40], [25260, 2400], [25290, 300],
        [47000, 100], [47040, 90],
        [70000, 60], [70100, 2900], [70200, 1500], [70290, 700],
    ]  # fmt: skip
    entries = [{**e, "progress_at_s": p} for e, p in zip(TIMETABLE, progress, strict=True)]
    write("c09_pass", {"run": RUN, "timetable": entries, "backlog_age": backlog})
    # The first disruption takes 230 s to recover where its bound is 115 s.
    slow = [{**entries[0], "progress_at_s": 25400}, *entries[1:]]
    late = [[25200, 40], [25400, 3000], [25430, 400], *backlog[3:]]
    write("c09_fail_slow", {"run": RUN, "timetable": slow, "backlog_age": late})
    # The last disruption's jobs never progress.
    stuck = [*entries[:2], {**entries[2], "progress_at_s": None}]
    write("c09_fail_stuck", {"run": RUN, "timetable": stuck, "backlog_age": backlog})


def alert(name: str, severity: str, start_s: int) -> dict:
    return {"name": name, "severity": severity, "start_s": start_s, "end_s": start_s + 900}


def watchdog(missing: bool = False) -> dict:
    samples = [[t, 1] for t in range(0, RUN["end_s"], 60)]
    if missing:
        samples = [s for s in samples if not 100000 <= s[0] < 100300]
    return {"step_s": 60, "samples": samples}


def record_c10() -> None:
    quiet = [alert("DsyHeartbeatTimeoutStorm", "warning", 70200), alert("DsyWatchdog", "info", 0)]
    base = {"run": RUN, "timetable": TIMETABLE, "alerts": quiet, "watchdog": watchdog()}
    write("c10_pass", base)
    page = alert("DsyContainerOOM", "critical", 150000)
    write("c10_fail_unexpected_page", {**base, "alerts": [*quiet, page]})
    write("c10_fail_watchdog", {**base, "watchdog": watchdog(missing=True)})


def record_c11() -> None:
    targets = {t: [[s, 1] for s in range(0, 600, 60)] for t in ("temporal", "broker", "worker")}
    volumes = {"minio": [[0, 0.31], [300, 0.52]], "postgres": [[0, 0.4], [300, 0.64]]}
    write("c11_pass", {"up": targets, "volumes": volumes})
    down = {**targets, "broker": [[s, 0 if 120 <= s < 300 else 1] for s in range(0, 600, 60)]}
    write("c11_fail_scrape", {"up": down, "volumes": volumes})
    write(
        "c11_fail_volume", {"up": targets, "volumes": {**volumes, "minio": [[0, 0.5], [300, 0.93]]}}
    )


def record_c12() -> None:
    early = {"start_s": 3600, "end_s": 7200}
    # 1 job per second early. The last 24 h run at 0.88, 0.91 and 0.88 of it.
    for name, late_rate, drift in (
        ("c12_pass", 0.91, 1_000),
        ("c12_fail_88", 0.88, 1_000),
        ("c12_fail_88_drift", 0.88, 90_000),
    ):
        completed = [[3600, 3600], [7200, 7200], [RUN["end_s"] - DAY, 100000]]
        completed.append([RUN["end_s"], 100000 + round(DAY * late_rate)])
        database = [[3600, 0], [7200, 3600 * 1_000], [RUN["end_s"] - DAY, 5e9]]
        database.append([RUN["end_s"], 5e9 + DAY * drift])
        write(
            name,
            {
                "run": RUN,
                "early_window": early,
                "late_window_s": DAY,
                "completed": completed,
                "database_bytes": database,
            },
        )


def job(job_id: str, disrupted_at: int, stored_at: int | None, **over) -> dict:
    """A job disrupted at `disrupted_at`, whose next attempt resumed from the checkpoint the store
    took at `stored_at`, or started again from the beginning when that is None."""
    resumed = None
    if stored_at is not None:
        resumed = {"stored_at_s": stored_at, "requested_at_s": disrupted_at + 75}
    return {
        "job_id": job_id,
        "started_at_s": 0,
        "disrupted_at_s": disrupted_at,
        "resumed_from": resumed,
        "status": "succeeded",
        "digest": "d1" * 32,
        "expected_digest": "d1" * 32,
    } | over


def record_c13() -> None:
    # The interval is 600 s and the heartbeat period 10 s: the first job loses 300 s, the second
    # 540 s, so the checkpoints of the index, which commit at segment ends, never enter the loss.
    good = [job("long-1", 3500, 3200), job("long-2", 7140, 6600)]
    shape = {"interval_s": 600, "heartbeat_s": 10}
    write("c13_pass", shape | {"jobs": good})
    # A checkpoint stored just after the last delivered heartbeat is lost: 610 s is the bound.
    write("c13_pass_at_bound", shape | {"jobs": [*good, job("long-3", 4610, 4000)]})
    # 900 s since the stored checkpoint is 1.5 intervals.
    write("c13_fail_loss", shape | {"jobs": [*good, job("long-3", 4500, 3600)]})
    write("c13_fail_just_over", shape | {"jobs": [*good, job("long-3", 4611, 4000)]})
    wrong = job("long-3", 4500, 4200, digest="e2" * 32)
    write("c13_fail_digest", shape | {"jobs": [*good, wrong]})


def record_c14() -> None:
    def at(t, live, paused=0):
        return {
            "t_s": t,
            "live": {"short": 900, "long": live},
            "paused": {"short": 0, "long": paused},
            "cap_global": 1000,
        }

    caps = {"samples": [at(0, 60), at(60, 59, 1), at(120, 60)]}
    pause = {
        "job_id": "long-1",
        "class": "long",
        "paused_at_s": 1000,
        "slot_released_at_s": 1030,
        "resume_requested_at_s": 4000,
        "resumed_at_s": 4090,
        "admitted_ahead": [],
    }
    write("c14_pass", {"pause": pause, "caps": caps})
    write("c14_fail_slow", {"pause": {**pause, "resumed_at_s": 4300}, "caps": caps})
    write("c14_fail_slot", {"pause": {**pause, "slot_released_at_s": None}, "caps": caps})
    write("c14_fail_ahead", {"pause": {**pause, "admitted_ahead": ["long-9"]}, "caps": caps})
    over = {"samples": [*caps["samples"], at(180, 101)]}
    write("c14_fail_caps", {"pause": pause, "caps": over})


def record_c15() -> None:
    key = "a" * 64
    other = "b" * 64
    write("c15_pass", {"slots": 2, "builds": {key: 2, other: 1}, "hash_failures": 0})
    write("c15_fail_builds", {"slots": 2, "builds": {key: 3, other: 1}, "hash_failures": 0})
    write("c15_fail_hash", {"slots": 2, "builds": {key: 2, other: 1}, "hash_failures": 1})


if __name__ == "__main__":
    for step in (
        record_c9, record_c10, record_c11, record_c12, record_c13, record_c14, record_c15,
    ):  # fmt: skip
        step()
