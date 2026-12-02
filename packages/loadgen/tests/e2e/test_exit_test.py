"""The T2 checks of the exit test of the load tool, one test for each step of section 7 of
`docs/delivery/epics/21-load-cli.md`, run against a deployed `ci` cluster:

    flock /tmp/dsy-cluster.lock env DSY_CLUSTER_LOCK_HELD=1 DSY_LOAD_API=<dispatch>,<control> \\
        nix develop -c uv run --frozen python -m pytest packages/loadgen/tests/e2e -m cluster

Step 1 is `test_step_1_*`, step 2 `test_step_2_*` and so on up to step 13. Step 14 is a command and
no test: `nix develop -c just pre-pr` and `nix develop -c just ci --checks`.
Steps 4 and 11 also need the observability stack, and skip unless DSY_OBS is `on`.
Step 12 loads Postgres with 100,000 rows and skips when DSY_LOAD_SKIP_100K holds a reason.
DSY_LOAD_STORE, when set, is the object store's `http://host:port` for the commands that read
results back.

The tests share one cluster in file order, each leaving it as it found it: a test that starts jobs
it does not wait for ends them with a cancel. The run directories stay under DSY_LOAD_STATE, so
`reconcile.json` and the ledger of every run are the evidence of the step.
"""

import base64
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.request

import pytest
from dsy_loadgen.arrival import read_depth
from dsy_loadgen.client import batch_key, is_faulty
from dsy_loadgen.control import selected
from dsy_loadgen.http import request
from dsy_loadgen.ledger import RunDir
from dsy_loadgen.observe import KUBE_CONTEXT
from dsy_loadgen.reconcile import Reads
from dsy_loadgen.scenario import parse, read

from .conftest import (
    PRESETS,
    SCENARIOS,
    clean,
    entries_by_outcome,
    ledger_of,
    new_run_id,
    reconcile_counts,
    requests_of,
    shown,
)

TENANT = "acme"
GRAFANA = "http://127.0.0.1:13000"
POLL_S = 2.0
MIXED_S = 3600
OBS_ON = pytest.mark.skipif(os.environ.get("DSY_OBS") != "on", reason="DSY_OBS is not on")


def store() -> list[str]:
    return ["--store-endpoint", named] if (named := os.environ.get("DSY_LOAD_STORE")) else []


def preset(name: str):
    scenario, _ = parse(read(PRESETS / f"{name}.yaml"))
    assert scenario is not None
    return scenario


def start(*args) -> subprocess.Popen:
    """A `dsy-load` process that the test watches while it runs."""
    return subprocess.Popen(
        [sys.executable, "-m", "dsy_loadgen", *map(str, args)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True,
    )  # fmt: skip


def cancel_all(api, dsy, run_id: str) -> None:
    for group in sorted({r.group for r in requests_of(run_id)}):
        done = dsy("control", run_id, "cancel", "--group", group, "--control-endpoint", api.control)
        assert done.returncode == 0, shown(done)


@pytest.fixture(scope="module")
def smoke(api, dsy) -> str:
    run_id = new_run_id("smoke")
    done = dsy("run", PRESETS / "smoke.yaml", "--run-id", run_id, "--endpoint", api.dispatch)
    assert done.returncode == 0, shown(done)
    return run_id


def test_step_1_validate_accepts_a_preset_and_names_an_unknown_tenant(dsy):
    done = dsy("validate", PRESETS / "smoke.yaml")
    assert (done.returncode, done.stdout.startswith("ok:")) == (0, True), shown(done)
    done = dsy("validate", SCENARIOS / "unknown-tenant.yaml")
    assert done.returncode == 1 and "reason: unknown-tenant:" in done.stderr, shown(done)


def test_step_2_smoke_completes_with_every_summary_equal_to_its_expected_one(api, dsy, smoke):
    done = dsy(
        "reconcile", smoke, "--control-endpoint", api.control, "--wait", "--verify", "1.0", *store()
    )
    assert done.returncode == 0, shown(done)
    counts = reconcile_counts(smoke)
    assert counts["completed"] == 10 and clean(counts), counts


def test_step_3_the_plan_is_stable_and_a_resume_sends_nothing(api, dsy, smoke):
    plans = [dsy("plan", PRESETS / "smoke.yaml") for _ in range(2)]
    assert [p.returncode for p in plans] == [0, 0] and plans[0].stdout == plans[1].stdout
    settled = dsy("reconcile", smoke, "--control-endpoint", api.control, "--wait")
    assert settled.returncode == 0, shown(settled)
    before = (len(ledger_of(smoke)), reconcile_counts(smoke))
    requests = sum(line.kind == "request" for line in ledger_of(smoke))
    done = dsy("run", PRESETS / "smoke.yaml", "--resume", smoke, "--endpoint", api.dispatch)
    assert done.returncode == 0, shown(done)
    assert sum(line.kind == "request" for line in ledger_of(smoke)) == requests
    again = dsy("reconcile", smoke, "--control-endpoint", api.control)
    assert again.returncode == 0, shown(again)
    plan_hash = plans[0].stdout.splitlines()[-1]
    print(f"ledger lines {before[0]} -> {len(ledger_of(smoke))}, plan {plan_hash}")
    assert reconcile_counts(smoke) == before[1]


@OBS_ON
def test_step_4_a_resent_call_answers_duplicate_and_the_publish_time_is_printed(api, dsy):
    run_id = new_run_id("resend")
    done = dsy("run", SCENARIOS / "resend-2k.yaml", "--run-id", run_id, "--endpoint", api.dispatch)
    assert done.returncode == 0, shown(done)
    assert entries_by_outcome(run_id) == {"accepted": 2000, "duplicate": 2000}
    keys = {r.batch_key for r in requests_of(run_id)}
    assert len(keys) == 1
    batch = Reads(api.base, api.control_base).batch(TENANT, keys.pop())
    assert batch is not None and batch["total"] == 2000
    assert "unpublished jobs reached 0" in done.stderr, shown(done)
    print(done.stderr.strip().splitlines()[-1])
    # The 2,000 jobs would otherwise drain behind step 5, which counts the tenant's depth.
    cancel_all(api, dsy, run_id)
    settled = dsy("reconcile", run_id, "--control-endpoint", api.control, "--wait")
    assert settled.returncode == 0, shown(settled)


def test_step_5_a_held_admission_leaves_2000_accepted_and_a_cancel_stops_them(api, dsy):
    from dsy_acceptance.e2e.intake import admission_held
    from dsy_clusterkit import CONTROL, kubectl

    def kube(*args: str) -> str:
        return kubectl(KUBE_CONTEXT, f"--namespace={CONTROL}", *args)

    def pods() -> list:
        listed = kube("get", "pods", "-l", "app.kubernetes.io/name=admission", "-o", "json")
        return json.loads(listed)["items"]

    def depth(run_id: str) -> int:
        done = dsy("status", run_id, "--json")
        assert done.returncode == 0, shown(done)
        cells = json.loads(done.stdout)["depth"].get(TENANT, {})
        return sum(n for row in cells.values() for n in row.values())

    run_id = new_run_id("held")
    with admission_held(kube, pods):
        done = dsy("run", PRESETS / "burst-2k.yaml", "--run-id", run_id, "--endpoint", api.dispatch)
        assert done.returncode == 0, shown(done)
        status = dsy("status", run_id, "--json")
        jobs = preset("burst-2k").jobs
        assert json.loads(status.stdout)["counts"] == {"accepted": jobs}, shown(status)
        assert depth(run_id) == jobs
        cancel_all(api, dsy, run_id)
        done = dsy("reconcile", run_id, "--control-endpoint", api.control, "--wait")
        assert done.returncode == 0, shown(done)
        counts = reconcile_counts(run_id)
        assert counts["stopped_expected"] == jobs and counts["lost"] == 0, counts
    assert depth(run_id) == 0


@pytest.mark.timeout(MIXED_S)
def test_step_6_mixed_ends_with_the_faulty_calls_failed_and_nothing_lost(api, dsy):
    scenario = preset("mixed")
    run_id = new_run_id("mixed")
    done = dsy(
        "run", PRESETS / "mixed.yaml", "--run-id", run_id, "--endpoint", api.dispatch,
        timeout=MIXED_S,
    )  # fmt: skip
    assert done.returncode == 0, shown(done)
    done = dsy("reconcile", run_id, "--control-endpoint", api.control, "--wait", timeout=MIXED_S)
    assert done.returncode == 0, shown(done)
    counts = reconcile_counts(run_id)
    fault = next(s.bundle.fault for s in scenario.shapes if s.bundle.fault)
    faulty = {
        t.name
        for t in scenario.tenants
        if t.shape == next(s.name for s in scenario.shapes if s.bundle.fault)
    }
    faulty_jobs = sum(
        r.entries
        for r in requests_of(run_id)
        if r.tenant in faulty and is_faulty(r.call_index, fault)
    )
    cancelled = next(c for c in scenario.controls if c.action == "cancel")
    chosen = sum(selected(cancelled.selector, n) for n in range(scenario.jobs))
    assert counts["failed_expected"] == faulty_jobs > 0
    assert counts["stopped_expected"] <= chosen
    assert (
        counts["stopped_expected"] + counts["completed"] + counts["failed_expected"]
        == scenario.jobs
    )
    assert clean(counts), counts


@pytest.mark.timeout(1200)
def test_step_7_a_paused_job_shows_paused_and_ends_succeeded(api, dsy):
    run_id = new_run_id("pause")
    key = batch_key("pause-resume", run_id, 0)
    reads = Reads(api.base, api.control_base)
    process = start(
        "run", SCENARIOS / "pause-resume.yaml", "--run-id", run_id, "--endpoint", api.dispatch
    )
    paused, deadline = False, time.monotonic() + 600
    while process.poll() is None and time.monotonic() < deadline:
        batch = reads.batch(TENANT, key) if RunDir(run_id).ledger.exists() else None
        paused = paused or bool(batch and batch["counts"].get("paused"))
        time.sleep(POLL_S)
    assert process.wait(timeout=60) == 0 and paused
    lines = ledger_of(run_id)
    actions = [line.action for line in lines if line.kind == "control"]
    assert actions == ["pause", "resume"], actions
    resumed = next(
        i for i, line in enumerate(lines) if line.kind == "control" and line.action == "resume"
    )
    observed = next(x for x in lines[resumed:] if x.kind == "observation" and x.name == "batch")
    assert not observed.value.get("paused"), observed.value
    done = dsy("reconcile", run_id, "--control-endpoint", api.control, "--wait")
    assert done.returncode == 0, shown(done)
    counts = reconcile_counts(run_id)
    assert counts["completed"] == 1 and clean(counts), counts


def test_step_8_an_aggregate_only_job_over_the_smoke_results_succeeds(api, dsy, smoke):
    done = dsy("aggregate", smoke, "--verify", "--control-endpoint", api.control, *store())
    assert done.returncode == 0, shown(done)
    assert "10 jobs" in done.stdout and "summary matches the expected one" in done.stdout, shown(
        done
    )
    print(done.stdout)


def test_step_9_calibrate_prints_the_ceiling_and_leaves_a_clean_ledger(api, dsy):
    run_id = new_run_id("calibrate")
    done = dsy(
        "calibrate",
        "--api",
        "--run-id",
        run_id,
        "--endpoint",
        api.dispatch,
        "--control-endpoint",
        api.control,
    )
    assert done.returncode == 0, shown(done)
    report = json.loads((RunDir(run_id).path / "calibrate.json").read_text())
    assert report["api"]["entries_per_s"] > 0 and report["api"]["calls_per_s"] > 0, report
    print(done.stdout)
    done = dsy("reconcile", run_id, "--control-endpoint", api.control, "--wait")
    assert done.returncode == 0 and clean(reconcile_counts(run_id)), shown(done)


@pytest.mark.timeout(1800)
def test_step_10_max_load_holds_the_depth_for_two_minutes_and_loses_nothing(api, dsy):
    scenario = preset("max-load")
    k, window_s, run_s = scenario.arrival.k, 120.0, 300.0
    run_id = new_run_id("maxload")
    process = start(
        "run", PRESETS / "max-load.yaml", "--run-id", run_id, "--endpoint", api.dispatch
    )
    samples: list[tuple[float, int]] = []
    began = time.monotonic()
    while time.monotonic() - began < run_s and process.poll() in (None, 0):
        try:
            depth = read_depth(lambda path: request(api.base + path), TENANT, ["standard"])
        except Exception:
            depth = -1
        samples.append((time.monotonic() - began, depth))
        time.sleep(POLL_S)
    if process.poll() is None:
        process.terminate()
    process.wait(timeout=60)
    reached = next((t for t, depth in samples if depth >= k), None)
    assert reached is not None, f"the depth never reached {k}: {samples[-5:]}"
    window = [depth for t, depth in samples if reached <= t <= reached + window_s]
    assert samples[-1][0] >= reached + window_s, "the run ended before the window did"
    below = longest = 0
    for depth in window:
        below = below + 1 if depth < k else 0
        longest = max(longest, below)
    assert longest <= 2, f"{longest} consecutive polls below {k}: {window}"
    cancel_all(api, dsy, run_id)
    done = dsy("reconcile", run_id, "--control-endpoint", api.control, "--wait", "--recover")
    assert done.returncode == 0, shown(done)
    counts = reconcile_counts(run_id)
    others = (
        "in_progress",
        "stuck",
        "unexpected",
        "unknown",
        "failed_expected",
        "rejected_expected",
        "paused_expected",
    )
    assert counts["lost"] == counts["duplicated"] == 0 and not any(
        counts[name] for name in others
    ), counts


@OBS_ON
def test_step_11_the_smoke_run_left_a_start_and_an_end_annotation(smoke):
    from dsy_clusterkit import state_dir

    credential = (state_dir() / "grafana.credential").read_text().strip()
    call = urllib.request.Request(
        f"{GRAFANA}/api/annotations?tags=load&limit=1000",
        headers={
            "Authorization": "Basic " + base64.b64encode(f"admin:{credential}".encode()).decode()
        },
    )
    with urllib.request.urlopen(call, timeout=10) as answer:
        annotations = json.load(answer)
    tags = {tag for a in annotations if smoke in a["text"] for tag in a["tags"]}
    assert {"start", "end"} <= tags, annotations[:3]


@pytest.mark.timeout(3600)
def test_step_12_one_call_of_100000_entries_is_accepted_and_cancelled_clean(api, dsy):
    if reason := os.environ.get("DSY_LOAD_SKIP_100K"):
        pytest.skip(reason)
    run_id = new_run_id("call100k")
    done = dsy("run", SCENARIOS / "call-100k.yaml", "--run-id", run_id, "--endpoint", api.dispatch)
    assert done.returncode == 0, shown(done)
    summary = json.loads(dsy("summary", run_id, "--json").stdout)
    assert summary["accepted"] == 100_000, summary
    print(f"accepted {summary['accepted']} in {summary['submit_duration_s']['max']} s")
    cancel_all(api, dsy, run_id)
    done = dsy("reconcile", run_id, "--control-endpoint", api.control, "--wait")
    assert done.returncode == 0, shown(done)


@pytest.mark.timeout(1800)
def test_step_13_a_killed_client_leaves_unknown_entries_that_a_resume_resolves(api, dsy):
    run_id = new_run_id("kill")
    scenario = SCENARIOS / "kill-resume-20k.yaml"
    run_args = ("run", scenario, "--endpoint", api.dispatch)
    process = start(*run_args, "--run-id", run_id)
    deadline = time.monotonic() + 120
    while not (RunDir(run_id).ledger.exists() and requests_of(run_id)):
        assert time.monotonic() < deadline and process.poll() is None, "the call never started"
        time.sleep(0.2)
    while entries_by_outcome(run_id).get("accepted", 0) < 1000:
        assert time.monotonic() < deadline and process.poll() is None, "no entry was answered"
        time.sleep(0.2)
    process.send_signal(signal.SIGKILL)
    process.wait(timeout=30)
    done = dsy("reconcile", run_id, "--control-endpoint", api.control)
    assert done.returncode == 1, shown(done)
    shutil.copy(RunDir(run_id).path / "reconcile.json", RunDir(run_id).path / "reconcile-1.json")
    assert reconcile_counts(run_id)["unknown"] > 0
    done = dsy(*run_args, "--resume", run_id)
    assert done.returncode == 0, shown(done)
    done = dsy("reconcile", run_id, "--control-endpoint", api.control)
    assert done.returncode == 0, shown(done)
    counts = reconcile_counts(run_id)
    assert counts["unknown"] == 0 and counts["duplicated"] == 0, counts
    cancel_all(api, dsy, run_id)
