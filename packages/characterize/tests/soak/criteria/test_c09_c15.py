"""Intent: C9 to C15 of the soak (spec 24, S.3) pass a recorded passing fixture and fail a recorded
failing one, with each expected value worked out from the fixture, each bound read from
contracts/baseline/README.md and each recovery or resume bound from the catalogue entry of
contracts/scenario/catalogue.yaml."""

import json
import re
from pathlib import Path

import pytest
import yaml
from dsy_characterize.soak.criteria import c09_c15
from dsy_characterize.soak.criteria.c09_c15 import c9, c10, c11, c12, c13, c14, c15, expected_alerts

ROOT = Path(__file__).resolve().parents[5]
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
README = (ROOT / "contracts/baseline/README.md").read_text()
POOLS = yaml.safe_load((ROOT / "contracts/temporal/pools.yaml").read_text())["pools"]
HEARTBEAT = POOLS["simulate"]["heartbeat_s"]
ENTRIES = yaml.safe_load((ROOT / "contracts/scenario/catalogue.yaml").read_text())["entries"]


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())["evidence"]


def readme_bound(criterion: str) -> float:
    row = re.search(rf"^\| {criterion} \|.*\| (?:max|min) \| ([\d.]+) \|", README, re.M)
    return float(row[1])


def entry(entry_id: str) -> dict:
    return next(e for e in ENTRIES if e["id"] == entry_id)


def estimate(entry_id: str, name: str) -> float:
    return entry(entry_id)["bound"]["inputs"][name]["value"]


def test_the_bounds_are_the_table_of_the_baseline_readme():
    for n in range(9, 16):
        assert c09_c15.bound(f"C{n}") == readme_bound(f"C{n}")


def test_the_volume_limit_is_the_ninety_percent_of_the_c11_row():
    assert c09_c15.VOLUME_LIMIT == 0.9


def test_every_recorded_timetable_entry_is_an_entry_of_the_catalogue():
    ids = {e["id"] for e in ENTRIES}
    for name in ("c09_pass", "c10_pass"):
        assert {d["scenario"] for d in fixture(name)["timetable"]} <= ids


# C9: the worker crash bound is heartbeat + 10 + 45 and the scheduler restart bound 10 + 45.
def test_c9_passes_recoveries_inside_the_bound_of_their_catalogue_entry():
    result = c9(fixture("c09_pass"))
    crash = (25290 - 25200) / (HEARTBEAT + estimate("worker_crash_hard", "backoff_s") + 45)
    assert (90, 115) == (25290 - 25200, HEARTBEAT + 10 + 45)
    assert result.verdict == "pass"
    assert result.value == pytest.approx(max(crash, 40 / 55, 200 / 235), abs=1e-4)
    assert result.bound == readme_bound("C9")


def test_c9_fails_a_recovery_of_230_seconds_over_a_bound_of_115():
    result = c9(fixture("c09_fail_slow"))
    assert (25430 - 25200, HEARTBEAT + 10 + 45) == (230, 115)
    assert (result.verdict, result.value) == ("fail", 2.0)
    assert "worker_crash_hard at 25200: 230 s of 115 s" in result.detail


def test_c9_fails_a_disruption_whose_jobs_never_progress_and_says_so():
    result = c9(fixture("c09_fail_stuck"))
    assert result.verdict == "fail"
    assert any("not recovered by the end of the run" in d for d in result.detail)


def test_c9_reads_a_bound_that_the_catalogue_entry_changes():
    entries = c09_c15.catalogue()
    longer = entries["worker_crash_hard"].model_copy(deep=True)
    longer.bound.inputs["backoff_s"].value = 130
    result = c9(fixture("c09_fail_slow"), {**entries, "worker_crash_hard": longer})
    assert (result.verdict, result.value) == ("pass", round(230 / (HEARTBEAT + 130 + 45), 4))


# C10: the real catalogue names an alert only under a hedge, so a required alert is made by adding
# one sentence to a real entry.
def test_the_real_catalogue_requires_no_alert_and_allows_the_hedged_storm():
    pairs = {e.id: expected_alerts(e) for e in c09_c15.catalogue().values()}
    named = {i: allowed for i, (_, allowed) in pairs.items() if allowed}
    assert all(not required for required, _ in pairs.values())
    assert set(named) == {
        e["id"] for e in ENTRIES if any(re.search(r"\bDsy[A-Za-z]+\b", s) for s in e["expected"])
    }
    assert set().union(*named.values()) == {"DsyHeartbeatTimeoutStorm"}


def test_c10_passes_an_allowed_alert_a_quiet_run_and_a_watchdog_that_never_goes_missing():
    result = c10(fixture("c10_pass"))
    assert (result.verdict, result.value) == ("pass", 0)


def test_c10_fails_a_page_that_no_disruption_allows():
    evidence = fixture("c10_fail_unexpected_page")
    window_ends = [d["ends_at_s"] for d in evidence["timetable"]]
    assert 150000 > max(window_ends) + 235
    result = c10(evidence)
    assert (result.verdict, result.value) == ("fail", 1)
    assert result.detail == ("unexpected page DsyContainerOOM at 150000",)


def test_c10_fails_an_alert_the_catalogue_entry_requires_and_that_did_not_fire():
    entries = c09_c15.catalogue()
    crash = entries["worker_crash_hard"].model_copy(deep=True)
    crash.expected.append("DsyHeartbeatTimeoutStorm fires")
    assert expected_alerts(crash)[0] == {"DsyHeartbeatTimeoutStorm"}
    result = c10(fixture("c10_pass"), {**entries, "worker_crash_hard": crash})
    assert (result.verdict, result.value) == ("fail", 1)
    assert result.detail == ("missing DsyHeartbeatTimeoutStorm for worker_crash_hard at 25200",)


def test_c10_counts_the_required_alert_as_fired_inside_the_window_of_its_disruption():
    entries = c09_c15.catalogue()
    crash = entries["worker_crash_hard"].model_copy(deep=True)
    crash.expected.append("DsyHeartbeatTimeoutStorm fires")
    evidence = fixture("c10_pass")
    evidence["alerts"].append(
        {
            "name": "DsyHeartbeatTimeoutStorm",
            "severity": "warning",
            "start_s": 25400,
            "end_s": 26000,
        }
    )
    assert c10(evidence, {**entries, "worker_crash_hard": crash}).value == 0


def test_c10_fails_a_watchdog_that_goes_missing_for_five_minutes():
    evidence = fixture("c10_fail_watchdog")
    result = c10(evidence)
    assert (result.verdict, result.value) == ("fail", 1)
    assert result.detail == ("DsyWatchdog absent from 99960 to 100320",)


def test_c10_fails_a_watchdog_that_reads_zero():
    evidence = fixture("c10_pass")
    evidence["watchdog"]["samples"][5][1] = 0
    assert c10(evidence).value == 1


# C11
def test_c11_passes_full_availability_and_volumes_under_ninety_percent():
    result = c11(fixture("c11_pass"))
    assert (result.verdict, result.value, result.bound) == ("pass", 1.0, 0.99)


def test_c11_fails_a_scrape_availability_of_one_third_down_on_one_target():
    evidence = fixture("c11_fail_scrape")
    down = 3  # the broker at 120, 180 and 240 s of ten samples
    assert sum(1 - v for _, v in evidence["up"]["broker"]) == down
    result = c11(evidence)
    assert result.verdict == "fail"
    assert result.value == round(1 - down / 30, 4)
    assert "lowest availability broker" in result.detail


def test_c11_fails_a_volume_at_93_percent_with_every_scrape_up():
    result = c11(fixture("c11_fail_volume"))
    assert (result.verdict, result.value) == ("fail", 1.0)
    assert "volume over 90%: minio 93%" in result.detail


# C12: the early rate is 1 job per second.
def test_c12_passes_the_last_day_at_91_percent_of_the_early_rate():
    result = c12(fixture("c12_pass"))
    assert (result.verdict, result.value) == ("pass", 0.91)


def test_c12_fails_the_last_day_at_88_percent_of_the_early_rate():
    result = c12(fixture("c12_fail_88"))
    assert (result.verdict, result.value, result.bound) == ("fail", 0.88, 0.9)


def test_c12_fails_a_run_that_completed_nothing_in_the_early_window_instead_of_dividing_by_zero():
    """A shakedown on one simulate slot completed two jobs in its first 85 s and then none."""
    evidence = fixture("c12_pass")
    start = evidence["early_window"]["start_s"]
    evidence["completed"] = [[t, 2.0 if t >= start else 0.0] for t, _ in evidence["completed"]]
    result = c12(evidence)
    assert (result.verdict, result.value) == ("fail", 0.0)
    assert result.detail[0].startswith("early 0.0 jobs per hour")


def test_c12_still_fails_88_percent_that_database_growth_explains_and_reports_the_growth():
    plain, explained = c12(fixture("c12_fail_88")), c12(fixture("c12_fail_88_drift"))
    assert (explained.verdict, explained.value) == ("fail", 0.88)
    assert (
        explained.detail[1] == "database growth early 3600000 B per hour, late 324000000 B per hour"
    )
    assert explained.detail[1] != plain.detail[1]


# C13: the interval is 600 s and the beat period of the worker 10 s, so the bound is 610 s. Intent:
# the checkpoint guarantee is progress lost, at most one interval plus one heartbeat per crash.
def test_c13_beat_period_is_the_one_the_worker_beats_at():
    from dsy_worker.activity import HEARTBEAT_EVERY_S

    assert fixture("c13_pass")["heartbeat_s"] == HEARTBEAT_EVERY_S


def test_c13_passes_disrupted_jobs_that_lose_at_most_one_interval_and_keep_their_digest():
    result = c13(fixture("c13_pass"))
    assert (3500 - 3200, 7140 - 6600, 600 + 10) == (300, 540, 610)
    assert (result.verdict, result.value) == ("pass", round(540 / 610, 4))


def test_c13_passes_a_loss_of_exactly_one_interval_and_one_heartbeat():
    result = c13(fixture("c13_pass_at_bound"))
    assert 4610 - 4000 == 610
    assert (result.verdict, result.value) == ("pass", 1.0)


def test_c13_fails_a_loss_one_second_over_one_interval_and_one_heartbeat():
    result = c13(fixture("c13_fail_just_over"))
    assert 4611 - 4000 == 611
    assert result.verdict == "fail"
    assert "long-3 lost 611 s" in result.detail


def test_c13_fails_a_job_that_lost_one_and_a_half_intervals():
    result = c13(fixture("c13_fail_loss"))
    assert 4500 - 3600 == 900
    assert (result.verdict, result.value) == ("fail", round(900 / 610, 4))
    assert "long-3 lost 900 s" in result.detail


def test_c13_fails_a_job_that_finishes_with_another_digest_inside_the_interval():
    result = c13(fixture("c13_fail_digest"))
    assert (result.verdict, result.value) == ("fail", round(540 / 610, 4))
    assert f"long-3 lost 300 s, succeeded with digest {'e2' * 32}" in result.detail


def test_c13_counts_a_job_that_resumed_from_nothing_from_the_start_of_its_task():
    evidence = fixture("c13_pass")
    evidence["jobs"][0]["resumed_from"] = None
    assert c13(evidence).value == round(3500 / 610, 4)


def test_c13_reads_the_stored_time_of_the_resumed_checkpoint_not_the_commits_of_the_index():
    # The 60 h job of the 72 h soak had its last indexed commit 19,474 s before the crash and
    # still resumed from a checkpoint stored 300 s before it.
    evidence = fixture("c13_pass")
    evidence["jobs"][0] |= {"disrupted_at_s": 106829, "checkpoint_at_s": [106829 - 19474]}
    evidence["jobs"][0]["resumed_from"]["stored_at_s"] = 106829 - 300
    assert c13(evidence).value == round(540 / 610, 4)


def test_c13_counts_no_loss_below_zero_for_a_checkpoint_stored_after_the_disruption():
    evidence = fixture("c13_pass")
    evidence["jobs"] = evidence["jobs"][:1]
    evidence["jobs"][0]["resumed_from"]["stored_at_s"] = 3510
    assert (c13(evidence).verdict, c13(evidence).value) == ("pass", 0.0)


# C14: the resume bound is the interval plus the heartbeat of ckpt_pause_resume, 60 + 60 s.
def test_c14_passes_a_resume_in_90_seconds_with_the_slot_released_and_the_caps_held():
    result = c14(fixture("c14_pass"))
    bound_s = estimate("ckpt_pause_resume", "interval_s") + HEARTBEAT
    assert 4090 - 4000 == 90 and bound_s == 120
    assert (result.verdict, result.value) == ("pass", 0.75)


def test_c14_fails_a_resume_that_takes_300_seconds_of_a_120_second_bound():
    result = c14(fixture("c14_fail_slow"))
    assert (result.verdict, result.value) == ("fail", 2.5)


def test_c14_fails_a_pause_that_did_not_release_its_slot_though_the_resume_was_in_time():
    result = c14(fixture("c14_fail_slot"))
    assert (result.verdict, result.value) == ("fail", 0.75)
    assert "the slot was not released before the resume request" in result.detail


def test_c14_fails_a_job_of_the_class_that_went_ahead_of_the_resume():
    result = c14(fixture("c14_fail_ahead"))
    assert result.verdict == "fail"
    assert "long-9 went ahead of the resume in its class" in result.detail


def test_c14_fails_a_cap_breach_and_not_the_paused_jobs():
    assert c14(fixture("c14_pass")).verdict == "pass"
    result = c14(fixture("c14_fail_caps"))
    assert result.verdict == "fail"
    assert any(d.startswith("cap breach t=180 long 101 over") for d in result.detail)


# C15
def test_c15_passes_two_builds_of_a_key_with_two_compile_slots():
    result = c15(fixture("c15_pass"))
    assert (result.verdict, result.value) == ("pass", 1.0)


def test_c15_fails_a_key_built_three_times_with_two_compile_slots():
    result = c15(fixture("c15_fail_builds"))
    assert (result.verdict, result.value) == ("fail", 1.5)
    assert f"{'a' * 64} built 3 times with 2 slots" in result.detail


def test_c15_fails_a_cached_wasm_that_failed_its_hash_check_though_the_builds_are_in_bound():
    result = c15(fixture("c15_fail_hash"))
    assert (result.verdict, result.value) == ("fail", 1.0)
    assert "hash check failures 1" in result.detail
