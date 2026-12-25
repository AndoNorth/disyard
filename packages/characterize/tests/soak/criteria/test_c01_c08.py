"""Intent: C1 to C8 of the soak (spec 24, S.2) pass a recorded passing fixture and fail a recorded
failing one, with each expected value worked out from the fixture and each bound read from
contracts/baseline/README.md."""

import json
import re
import statistics
from collections import Counter
from pathlib import Path

import pytest
import yaml
from dsy_characterize.soak.criteria import bounds, c01_c08
from dsy_characterize.soak.criteria.c01_c08 import (
    c1,
    c2,
    c3,
    c4,
    c5,
    c6,
    c7,
    c8,
    oom_killed,
)

ROOT = Path(__file__).resolve().parents[5]
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
README = (ROOT / "contracts/baseline/README.md").read_text()


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())["evidence"]


def readme_bound(criterion: str) -> float:
    row = re.search(rf"^\| {criterion} \|.*\| (?:max|min) \| ([\d.]+) \|", README, re.M)
    return float(row[1])


def test_the_bounds_are_the_table_of_the_baseline_readme():
    for n in range(1, 9):
        assert bounds.bound(f"C{n}") == readme_bound(f"C{n}")


def test_the_c8_bound_is_the_schedule_to_start_of_the_pools_table():
    pools = yaml.safe_load((ROOT / "contracts/temporal/pools.yaml").read_text())["pools"]
    assert {p["schedule_to_start_s"] for p in pools.values()} == {readme_bound("C8")}


def test_c1_passes_a_run_with_no_lost_and_no_duplicated_job():
    result = c1(fixture("c01_pass"))
    assert (result.verdict, result.value, result.bound) == ("pass", 0, readme_bound("C1"))


def test_c1_fails_one_lost_and_one_duplicated_job_and_names_both():
    evidence = fixture("c01_fail")
    result = c1(evidence)
    keys = {i["class"]: i["key"] for i in evidence["reconcile"]["non_clean"]}
    assert set(keys) == {"lost", "duplicated"}
    assert (result.verdict, result.value) == ("fail", 2)
    assert f"lost {keys['lost']}" in result.detail
    assert f"duplicated {keys['duplicated']}" in result.detail


def test_c1_shows_a_pause_without_failing_it():
    evidence = fixture("c01_pass")
    evidence["reconcile"]["counts"]["paused_expected"] = 3
    result = c1(evidence)
    assert result.verdict == "pass"
    assert "paused_expected 3" in result.detail


def completions(evidence: dict) -> tuple[int, int]:
    """Jobs with a second completion and tasks with a second committed attempt, counted over the
    rows of the fixture without the criterion's helpers."""
    rows = evidence["events"]
    done = Counter(
        r["job_id"] for r in rows if re.search(r"\.job\.(succeeded|failed)\.", r["type"])
    )
    commits = Counter((r["job_id"], r["task_id"]) for r in rows if ".task.succeeded." in r["type"])
    return sum(n > 1 for n in done.values()), sum(n > 1 for n in commits.values())


def test_c2_passes_one_completion_per_job_and_one_committed_attempt_per_task():
    evidence = fixture("c02_pass")
    assert completions(evidence) == (0, 0)
    assert (c2(evidence).verdict, c2(evidence).value) == ("pass", 0)


def test_c2_fails_a_second_completion_and_a_second_committed_attempt():
    evidence = fixture("c02_fail")
    jobs, tasks = completions(evidence)
    assert (jobs, tasks) == (1, 1)
    assert (c2(evidence).verdict, c2(evidence).value) == ("fail", jobs + tasks)


def test_c2_passes_the_second_commit_of_a_compile_task_that_follows_a_resume():
    """Intent: C2 counts once per resume (#1232). A resumed patch run committed `c0-build` on
    attempt 1 at 61 s and on attempt 2 at 64 s, with `job.resumed` at 63 s between them."""
    evidence = fixture("c02_pass_resumed")
    assert [r["attempt"] for r in evidence["events"] if ".task.succeeded." in r["type"]] == [1, 2]
    assert (c2(evidence).verdict, c2(evidence).value) == ("pass", 0)


def test_c2_fails_a_third_commit_that_no_resume_precedes_and_names_it():
    """Intent: C2 counts once per resume (#1232): one resume allows one more commit, so attempt 3
    at 65 s after the only resume at 63 s is a real second commit."""
    result = c2(fixture("c02_fail_recommitted"))
    assert (result.verdict, result.value) == ("fail", 1)
    assert [d for d in result.detail if d.endswith(" c0-build 3")]


def test_c2_counts_a_redelivered_event_once():
    evidence = fixture("c02_pass")
    evidence["events"] += evidence["events"]
    assert c2(evidence).value == 0


def test_c3_passes_when_every_recomputed_digest_equals_the_reported_one():
    assert (c3(fixture("c03_pass")).verdict, c3(fixture("c03_pass")).value) == ("pass", 0)


def test_c3_fails_the_digest_that_differs_and_names_its_task():
    evidence = fixture("c03_fail")
    job = evidence["verify"][0]
    want = {d["task"]: d["digest"] for d in job["recomputed"]}
    differing = [d["task"] for d in job["reported"] if d["digest"] != want[d["task"]]]
    result = c3(evidence)
    assert (result.verdict, result.value) == ("fail", len(differing))
    assert result.detail == (f"{job['job_id']} {differing[0]}",)


def test_c4_subtracts_the_poison_of_the_timetable_before_the_check():
    evidence = fixture("c04_pass")
    seen = sum(evidence["dead_letters"].values())
    injected = sum(e["scenario"].startswith("poison_") for e in evidence["timetable"])
    assert seen == injected == 2
    assert (c4(evidence).verdict, c4(evidence).value) == ("pass", 0)


def test_c4_fails_a_dead_letter_that_the_timetable_did_not_inject():
    evidence = fixture("c04_fail")
    result = c4(evidence)
    assert sum(evidence["dead_letters"].values()) - 2 == 1
    assert (result.verdict, result.value) == ("fail", 1)


def test_c4_does_not_count_a_poison_that_was_never_dead_lettered_as_a_stray():
    evidence = fixture("c04_pass")
    evidence["dead_letters"] = {"MALFORMED": 0}
    assert c4(evidence).value == 0


def test_the_poison_entries_are_the_catalogue_entries_that_dead_letter():
    entries = yaml.safe_load((ROOT / "contracts/scenario/catalogue.yaml").read_text())["entries"]
    dead_lettering = {
        e["id"] for e in entries if any("dead-lettered" in line for line in e["expected"])
    }
    assert c01_c08.POISONING == dead_lettering


def test_c5_passes_flat_memory_with_no_kill():
    result = c5(fixture("c05_pass"))
    assert (result.verdict, result.bound) == ("pass", readme_bound("C5"))
    assert result.value <= readme_bound("C5")


def test_c5_passes_stores_whose_memory_events_max_rose_at_their_limit_with_no_kill():
    """Intent: a shakedown whose Postgres and object store kept reaching their memory limit as their
    page cache filled it passes C5, since their `max` rose but nothing was OOM killed and no
    working set grew past the bound."""
    evidence = fixture("c05_pass_store_reclaim")
    rose = {
        name: (parts["memory_events_max"][0][1], parts["memory_events_max"][-1][1])
        for name, parts in evidence["components"].items()
        if parts["memory_events_max"][-1][1] > parts["memory_events_max"][0][1]
    }
    assert rose == {"temporaldb": (23731, 27562), "objectstore": (6610, 8220)}
    assert oom_killed(evidence) == []
    result = c5(evidence)
    assert result.verdict == "pass"
    assert result.value <= readme_bound("C5")


def test_c5_fails_a_late_maximum_over_the_bound_of_the_mid_run_median():
    evidence = fixture("c05_fail_ratio")
    series = evidence["components"]["admission"]["memory_bytes"]
    third = len(series) // 3
    mid = statistics.median(v for _, v in series[third : 2 * third])
    late = max(v for _, v in series[2 * third :])
    result = c5(evidence)
    assert result.value == pytest.approx(late / mid, abs=1e-4)
    assert result.value > readme_bound("C5")
    assert result.verdict == "fail"


def test_c5_fails_an_oom_killed_component_in_a_flat_series():
    evidence = fixture("c05_pass")
    evidence["components"]["admission"]["oom_killed"] = True
    assert c5(evidence).verdict == "fail"


def test_c5_fails_a_ratio_just_over_the_bound_that_a_looser_bound_would_pass():
    over = readme_bound("C5") + 0.02
    evidence = fixture("c05_pass")
    # Nine samples: the middle three are 100 and the last three peak at over times that.
    flat = [100.0] * 6 + [100.0, over * 100, 100.0]
    evidence["components"] = {
        "temporal": {
            **evidence["components"]["temporal"],
            "memory_bytes": [[i, v] for i, v in enumerate(flat)],
        }
    }
    evidence["run"] = {"start_s": 0, "end_s": 9}
    result = c5(evidence)
    assert result.value == pytest.approx(over)
    assert result.verdict == "fail"


def test_c6_passes_a_restart_that_a_disruption_of_the_timetable_covers():
    result = c6(fixture("c06_pass"))
    assert (result.verdict, result.value) == ("pass", 0)


def test_c6_fails_a_pod_uid_change_that_no_disruption_covers():
    evidence = fixture("c06_fail")
    result = c6(evidence)
    assert (result.verdict, result.value) == ("fail", 1)
    assert result.detail == ("uid_change admission at 100000",)


def test_c6_fails_a_restart_of_another_component_inside_the_window():
    evidence = fixture("c06_pass")
    evidence["changes"][0]["component"] = "admission"
    assert c6(evidence).value == 1


def test_c7_passes_samples_at_the_caps_and_shows_the_paused_jobs():
    evidence = fixture("c07_pass")
    result = c7(evidence)
    assert (result.verdict, result.value) == ("pass", 0)
    assert "paused at most 30" in result.detail


def test_c7_fails_a_sample_over_a_class_cap():
    caps = yaml.safe_load((ROOT / "contracts/tenancy/tenancy.yaml").read_text())["profiles"]["soak"]
    long_cap = caps["caps"]["job_class"]["long"]["value"]
    evidence = fixture("c07_fail")
    over = [s for s in evidence["samples"] if s["live"]["long"] > long_cap]
    assert len(over) == 1
    result = c7(evidence)
    assert (result.verdict, result.value) == ("fail", 1)
    assert f"long {over[0]['live']['long']} over {long_cap}" in result.detail[0]


def test_c7_fails_a_sample_over_the_global_cap_but_not_paused_jobs():
    evidence = fixture("c07_pass")
    evidence["samples"][1]["paused"]["long"] = 5000
    assert c7(evidence).value == 0
    evidence["samples"][2]["cap_global"] = 900
    assert c7(evidence).value == 1


def test_c8_passes_figures_under_the_bound_at_the_end():
    evidence = fixture("c08_pass")
    result = c8(evidence)
    assert result.value == max(evidence["end"].values()) < readme_bound("C8")
    assert result.verdict == "pass"


def test_c8_does_not_judge_the_max_load_window_and_lists_its_figures():
    """Intent: the captain's ruling after the 6 h rehearsals, that C8 judges the end of the run
    only, since the max-load window holds its depth above the global cap on purpose. A rehearsal
    whose window backlog went over the bound and whose end was healthy passes C8 on its end."""
    evidence = fixture("c08_pass_max_load_window")
    assert evidence["max_load_window"]["backlog_age_s"] > readme_bound("C8")
    result = c8(evidence)
    assert (result.verdict, result.value) == ("pass", 14.363157894736842)
    assert result.detail == (
        "worst end admission_wait_s",
        "max-load window, not judged: admission_wait_histogram_p99_s 3545.22, "
        "backlog_age_s 1809.18, placement_s 0.00099",
    )


def test_c8_fails_a_wait_over_the_bound_at_the_end():
    """Intent: the same ruling keeps the end judged. A rehearsal that ended with its short jobs
    waiting an hour for admission fails C8."""
    result = c8(fixture("c08_fail_end"))
    assert (result.verdict, result.value) == ("fail", 3552.017142857143)
    assert result.detail[0] == "worst end admission_wait_s"


def job(job_id, tenant, priority_class, accepted_s, admitted_s):
    return {
        "job_id": job_id,
        "tenant": tenant,
        "priority_class": priority_class,
        "accepted_s": accepted_s,
        "admitted_s": admitted_s,
    }


# A window of 2,000 s to 2,300 s. The first job was admitted before it and is not in the export.
WINDOW_JOBS = [
    job("00000000-0000-4000-8000-000000000001", "steady", "standard", 100, 2010),
    job("00000000-0000-4000-8000-000000000002", "acme", "standard", 900, 2100),
    job("00000000-0000-4000-8000-000000000003", "steady", "standard", 1500, 2290),
    job("00000000-0000-4000-8000-000000000004", "acme", "standard", 1000, 2400),
    job("00000000-0000-4000-8000-000000000005", "steady", "standard", 1800, None),
    job("00000000-0000-4000-8000-000000000006", "steady", "bulk", 50, 2200),
    job("00000000-0000-4000-8000-000000000007", "acme", "bulk", 700, None),
    job("00000000-0000-4000-8000-000000000008", "acme", "bulk", 2250, None),
]


def test_c8_reads_each_class_waits_from_the_event_times_of_the_window():
    """Intent: the histogram p99 of the window is a bucket-interpolated figure and never counts a
    job still waiting, so C8 reports the measured longest wait, p50 and p99 of the jobs admitted in
    the window, and the count and oldest age of those waiting at its end, per priority class."""
    evidence = fixture("c08_pass_max_load_window")
    evidence["window_admissions"] = {"start_s": 2000, "end_s": 2300, "jobs": WINDOW_JOBS}
    detail = c8(evidence).detail
    assert detail[2:] == (
        "max-load window bulk, not judged: 1 admitted, longest wait 2150 s, p50 2150 s, "
        "p99 2150 s; 2 waiting at the window's end, oldest 1600 s",
        "max-load window standard, not judged: 3 admitted, longest wait 1910 s, p50 1200 s, "
        "p99 1910 s; 2 waiting at the window's end, oldest 1300 s",
    )


def test_c8_of_a_class_with_nothing_admitted_in_the_window_has_no_wait_figures():
    evidence = fixture("c08_pass_max_load_window")
    jobs = [job("00000000-0000-4000-8000-000000000009", "acme", "bulk", 700, None)]
    evidence["window_admissions"] = {"start_s": 2000, "end_s": 2300, "jobs": jobs}
    assert c8(evidence).detail[2] == (
        "max-load window bulk, not judged: 0 admitted, longest wait none, p50 none, p99 none; "
        "1 waiting at the window's end, oldest 1600 s"
    )
