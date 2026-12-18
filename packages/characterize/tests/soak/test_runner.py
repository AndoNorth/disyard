"""Intent: the soak runner (spec 24, Q.1) runs the load and the timetable in order for the length of
the run, monitors it, stops the load at the end or at an abort, stops the max-load load and
cancels its open jobs at the end of its window (a cancellation that fails is a note of the result,
since a rehearsal that left them open failed C5, C8 and C12), cancels the open jobs of every load
it started once an aborted run's final export is read (so the next run finds the cluster quiet
with no cancel by hand; each outcome is a note of the result), and writes a result that passes
`check.sh --as soak`; a rehearsal says so, an abort carries its cause, `run` refuses without a
baseline and accepts a `baselines.md` row copied from a report of the same host, the result carries
that report's host class, and `soak.sh` refuses while another process holds the cluster lock. A
full run resumes its paused 60 h job with the committed patch template unless the environment
names another, and refuses a template it cannot use. The loop runs against `FakeCluster` and
recorded evidence on a virtual clock."""

import json
import os
import shutil
import subprocess
import sys
import threading
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from dsy_characterize.harness import limit as limit_detector
from dsy_characterize.harness import preflight
from dsy_characterize.model import Host
from dsy_characterize.report.layout import RunFolder
from dsy_characterize.soak import export, patch, runner
from dsy_characterize.soak import pause as ps
from dsy_characterize.soak import timetable as tt
from dsy_characterize.soak.scenario import load as load_preset
from dsy_faults.fake import FakeCluster
from dsy_loadgen.client import Sources, build_template
from dsy_workloads import bundle as workload_bundle

ROOT = Path(__file__).resolve().parents[4]
HOUR = 3600
HOST = Host(cpu_model="test cpu", cores=8, ram_mib=20480, kernel="6.6", wsl=True)
MEASURED_PATH = ROOT / "docs/characterization/2026-12-08-harness-nodesize-default-2g-33f536fe.json"
MEASURED = json.loads(MEASURED_PATH.read_text())
COMPRESSED = runner.Mode("compressed", HOUR, True)
SIMULATE_LABELS = {"app.kubernetes.io/name": "simulate-worker"}


class Clock:
    def __init__(self):
        self.t = 0.0

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.t += seconds


class StubLoad:
    def __init__(self, name, clock, log):
        self.name = name
        log.append(("start", name, clock.t))
        self.log, self.clock = log, clock

    def stop(self):
        self.log.append(("stop", self.name, self.clock.t))

    def failed(self):
        return None


class Source:
    """Recorded evidence, and the record of each export the runner asked for."""

    def __init__(self, evidence):
        self.evidence = evidence
        self.records = []

    def collect(self, record=None):
        self.records.append(record)
        return export.Collection(self.evidence)


class Expiry:
    def __init__(self, log):
        self.log = log

    def begin(self):
        self.log.append("begin")

    def observe(self, hour):
        self.log.append(f"observe {hour}")
        return "present"

    def end(self):
        self.log.append("end")


def ready(findings=()):
    return lambda: preflight.Result(HOST, "warm", list(findings))


@pytest.fixture
def world(tmp_path, recorded):
    clock, log, fired = Clock(), [], []
    cluster = FakeCluster({"simulate-worker": ("dsy-workers", 1, SIMULATE_LABELS)})

    def inject(cluster, entry, seed):
        fired.append((entry.id, seed, clock.t))

    class World:
        pass

    w = World()
    w.clock, w.log, w.fired, w.cluster = clock, log, fired, cluster
    w.folder = RunFolder(tmp_path, "run-1").create()
    w.slots = {"simulate": 1}
    w.stopped = False
    w.ports = runner.Ports(
        cluster=cluster,
        injectors={i: inject for i in tt.DISRUPTIONS} | {"poison_message": inject},
        preflight=ready(),
        read_slots=lambda: dict(w.slots),
        start_load=lambda name, fault_in_s: StubLoad(name, clock, log),
        monitor=lambda: {},
        source=Source(recorded.passing()),
        now=clock.now,
        sleep=clock.sleep,
    )
    return w


def go(w, mode=COMPRESSED, seed=5):
    return runner.run_soak(mode, w.ports, w.folder, seed, "a" * 40, date(2026, 12, 11))


def accepted(path, check_baseline, kind):
    done = check_baseline(path, kind)
    assert done.returncode == 0, done.stderr


def test_a_compressed_hour_runs_the_timetable_in_order_and_writes_a_valid_result(
    world, check_baseline
):
    outcome = go(world)
    table = tt.generate(5, COMPRESSED.length_s, True)
    assert outcome.exit_code == runner.COMPLETED
    ran = [(s, seed) for s, seed, _ in world.fired]
    assert ran == [
        (e.scenario, e.seed) for e in table.entries if e.scenario in world.ports.injectors
    ]
    assert [t for _, _, t in world.fired] == [e.at_s for e in table.entries][: len(ran)]
    assert world.clock.t == COMPRESSED.length_s
    result = world.folder.path / "soak-result.json"
    document = json.loads(result.read_text())
    assert document["header"]["rehearsal"] is True
    assert set(export.verdicts(document)) == {f"C{n}" for n in range(1, 16)}
    accepted(result, check_baseline, "soak")
    accepted(world.folder.path / "timetable.json", check_baseline, "timetable")
    assert "Soak result" in (world.folder.path / "soak-result.md").read_text()


def test_each_entry_is_marked_on_the_dashboards_between_the_run_start_and_end(world):
    go(world)
    marks = world.cluster.annotations
    assert marks[0] == "soak compressed: start"
    assert marks[-1] == "soak compressed: end"
    assert any(m.endswith(": pass") for m in marks)


def test_the_load_starts_at_its_time_and_stops_at_the_end(world):
    go(world)
    starts = [(name, t) for kind, name, t in world.log if kind == "start"]
    table = tt.generate(5, COMPRESSED.length_s, True)
    window = table.max_load_window
    assert starts[:4] == [(n, 0.0) for n in runner.ALWAYS]
    maxload = dict(starts)["soak-maxload-short"]
    assert window[0] <= maxload < window[0] + runner.TICK_S
    assert "soak-long-60h" not in dict(starts)
    stops = [t for kind, name, t in world.log if kind == "stop" and name != "soak-maxload-short"]
    assert stops and set(stops) == {float(COMPRESSED.length_s)}


def test_the_full_run_carries_the_60_hour_job_and_reads_the_scratch_bucket_at_hours_27_and_50(
    world,
):
    world.ports.expiry = Expiry(world.log)
    full = runner.MODES["run"]
    outcome = go(world, full)
    assert outcome.exit_code == runner.COMPLETED
    assert ("start", "soak-long-60h", 0.0) in world.log
    assert [x for x in world.log if isinstance(x, str)] == [
        "begin",
        "observe 27",
        "observe 50",
        "end",
    ]
    assert (
        json.loads((world.folder.path / "soak-result.json").read_text())["header"]["rehearsal"]
        is False
    )
    assert any(n == "scratch bucket at hour 27: present" for n in outcome.notes), outcome.notes


def test_a_full_run_exports_every_6_hours_and_once_more_at_its_end(world):
    full = runner.MODES["run"]
    go(world, full)
    records = world.ports.source.records
    table = tt.generate(5, full.length_s, False)
    hours = [r.upto_s / HOUR for r in records]
    assert [int(h) for h in hours] == list(range(6, 73, 6))
    assert all(
        r.upto_s - h * HOUR < runner.TICK_S for r, h in zip(records, range(6, 73, 6), strict=True)
    )
    assert [r.final for r in records] == [False] * 11 + [True]
    for r in records:
        assert [e["at_s"] for e in r.ran] == [
            e.at_s
            for e in table.entries
            if e.at_s <= r.upto_s and e.scenario in world.ports.injectors
        ]
    assert records[-1].ledgers[:4] == [export.ledger_id("run-1", n) for n in runner.ALWAYS]


def test_an_export_that_fails_mid_run_is_a_note_and_the_run_completes(world):
    class Flaky(Source):
        def collect(self, record=None):
            if not record.final:
                raise OSError("prometheus is unreachable")
            return super().collect(record)

    world.ports.source = Flaky(world.ports.source.evidence)
    outcome = go(world, runner.MODES["run"])
    failed = [n for n in outcome.notes if n.endswith("failed: prometheus is unreachable")]
    assert outcome.exit_code == runner.COMPLETED
    assert len(failed) == 11
    assert failed[0].startswith("export at 216")


def test_the_run_goes_on_to_its_next_disruption_while_an_export_is_still_reading(world):
    released = threading.Event()
    finished = []

    class Slow(Source):
        def collect(self, record=None):
            if not record.final and not self.records:
                finished.append(released.wait(timeout=10))
            return super().collect(record)

    def inject(cluster, entry, seed):
        world.fired.append((entry.id, seed, world.clock.t))
        if world.clock.t > 6 * HOUR:
            released.set()

    world.ports.source = Slow(world.ports.source.evidence)
    world.ports.injectors = dict.fromkeys(world.ports.injectors, inject)
    outcome = go(world, runner.MODES["run"])
    table = tt.generate(5, runner.MODES["run"].length_s, False)
    assert finished == [True]
    assert [t for _, _, t in world.fired] == [
        e.at_s for e in table.entries if e.scenario in world.ports.injectors
    ]
    assert outcome.exit_code == runner.COMPLETED


def test_a_final_export_that_fails_aborts_every_criterion_with_its_reason(world):
    class Down(Source):
        def collect(self, record=None):
            raise OSError("prometheus is unreachable")

    world.ports.source = Down({})
    outcome = go(world)
    document = json.loads((world.folder.path / "soak-result.json").read_text())
    assert outcome.exit_code == runner.ABORTED
    assert set(export.verdicts(document).values()) == {"abort"}
    assert document["abort"]["evidence"][0] == (
        "C1: no evidence was collected: the final export failed: OSError: prometheus is unreachable"
    )


def test_a_temporal_retention_not_longer_than_the_export_interval_refuses_the_run(
    world, monkeypatch
):
    windows = preflight.read_retention() | {"temporal": 6 * HOUR}
    monkeypatch.setattr(preflight, "read_retention", lambda: windows)
    outcome = go(world)
    assert outcome.exit_code == runner.REFUSED
    assert "not shorter than the 6 h retention of temporal" in outcome.refusal
    assert world.log == [] and world.fired == []


def test_a_slot_that_drifts_aborts_as_infrastructure_stops_the_load_and_skips_later_entries(
    world, check_baseline
):
    def read():
        return {"simulate": 1 if world.clock.t < 1000 else 2}

    world.ports.read_slots = read
    outcome = go(world)
    document = json.loads((world.folder.path / "soak-result.json").read_text())
    assert outcome.exit_code == runner.ABORTED
    assert document["abort"]["cause"] == "infrastructure"
    assert document["abort"]["evidence"] == ["slots drifted: simulate had 1 at the start and 2 now"]
    started = [n for kind, n, _ in world.log if kind == "start"]
    assert sorted(n for kind, n, t in world.log if kind == "stop" and t == 1020.0) == sorted(
        started
    )
    assert all(t < 1020 for _, _, t in world.fired)
    assert world.cluster.annotations[-2].startswith("soak compressed: abort, slots drifted")
    accepted(world.folder.path / "soak-result.json", check_baseline, "soak")


def test_an_operator_abort_is_recorded_with_its_cause(world):
    world.ports.abort_requested = lambda: world.clock.t >= 300
    outcome = go(world)
    document = json.loads((world.folder.path / "soak-result.json").read_text())
    assert outcome.exit_code == runner.ABORTED
    assert document["abort"]["evidence"] == ["the operator asked for an abort"]


def test_a_criterion_without_evidence_makes_the_run_an_abort_with_that_cause(
    world, check_baseline, recorded
):
    evidence = recorded.passing()
    del evidence["C8"]
    world.ports.source = Source(evidence)
    outcome = go(world)
    document = json.loads((world.folder.path / "soak-result.json").read_text())
    assert outcome.exit_code == runner.ABORTED
    assert export.verdicts(document)["C8"] == "abort"
    assert document["abort"]["evidence"] == ["C8: no evidence was collected"]
    accepted(world.folder.path / "soak-result.json", check_baseline, "soak")


def test_a_failed_criterion_exits_1_and_is_a_defect_when_nothing_explains_it(world, recorded):
    world.ports.source = Source(recorded.passing() | {"C1": recorded("c01_fail")})
    outcome = go(world)
    document = json.loads((world.folder.path / "soak-result.json").read_text())
    assert outcome.exit_code == runner.FAILED
    assert document["criteria"]["C1"]["triage"] == "defect"


def test_a_preflight_warning_explains_a_failed_criterion_and_is_noted(world, recorded):
    world.ports.preflight = ready([preflight.Finding("daemon-quiet", "warn", "busy daemon")])
    world.ports.source = Source(recorded.passing() | {"C1": recorded("c01_fail")})
    outcome = go(world)
    document = json.loads((world.folder.path / "soak-result.json").read_text())
    assert document["criteria"]["C1"]["triage"] == "explained"
    assert "preflight daemon-quiet: busy daemon" in outcome.notes


def test_a_failed_preflight_refuses_the_run_before_anything_starts(world):
    world.ports.preflight = ready([preflight.Finding("disk-budget", "fail", "3 MiB free")])
    outcome = go(world)
    assert outcome.exit_code == runner.REFUSED
    assert outcome.refusal == "preflight failed: disk-budget: 3 MiB free"
    assert world.log == [] and world.cluster.annotations == []
    assert not (world.folder.path / "soak-result.json").exists()


def test_the_limit_detector_marks_an_oom_on_the_dashboards_once(world):
    def monitor():
        return {
            "simulate": limit_detector.Sample(
                t=world.clock.t, completed=0, in_flight=0, memory_max=1, oom_killed=True
            )
        }

    world.ports.monitor = monitor
    outcome = go(world)
    assert world.cluster.annotations.count("limit: simulate oom_killed") == 1
    assert [n for n in outcome.notes if n.startswith("limit simulate oom_killed")]


def test_an_exited_load_is_a_note_and_not_an_abort(world):
    class Dead(StubLoad):
        def failed(self):
            return "load soak-flood exited 3"

    world.ports.start_load = lambda name, fault_in_s: Dead(name, world.clock, world.log)
    outcome = go(world)
    assert outcome.exit_code == runner.COMPLETED
    assert outcome.notes == ["load soak-flood exited 3"]


def test_the_load_plan_puts_the_max_load_presets_at_the_window_start():
    plan = runner.load_plan(runner.MODES["run"], (40 * HOUR, 46 * HOUR))
    assert (40 * HOUR, "soak-maxload-short") in plan
    assert (36 * HOUR, "soak-aggregate") in plan
    assert [t for t, _ in plan] == sorted(t for t, _ in plan)


def test_the_max_load_load_stops_and_its_open_jobs_are_cancelled_at_the_window_end(world):
    # A rehearsal that left 2,348 max-load jobs open at its end failed C5, C8 and C12.
    cancelled = []
    world.ports.cancel_open = lambda name: cancelled.append((name, world.clock.t))
    outcome = go(world)
    end_s = tt.generate(5, COMPRESSED.length_s, True).max_load_window[1]
    assert outcome.exit_code == runner.COMPLETED
    stops = [t for kind, name, t in world.log if kind == "stop" and name == "soak-maxload-short"]
    assert len(stops) == 1 and end_s <= stops[0] < end_s + 120
    assert [name for name, _ in cancelled] == ["soak-maxload-short"]
    assert end_s <= cancelled[0][1] < end_s + 120


def test_a_failed_window_cancellation_is_a_note_of_the_result(world):
    # What `cancel_open_jobs` raised when the dispatch API did not answer.
    refused = "load-test control exited 4: refused: 127.0.0.1:1 unreachable, is the cluster up"

    def refuse(name):
        raise RuntimeError(refused)

    world.ports.cancel_open = refuse
    outcome = go(world)
    assert outcome.notes == [f"cancel of the open jobs of soak-maxload-short failed: {refused}"]
    assert outcome.notes[0] in (world.folder.path / "soak-result.md").read_text()


# What `dsy-load control <ledger> cancel --sample 1.0` counted for each load of the shakedown that
# was aborted on 12 December 2026 and cancelled by hand.
PRINTED = {
    "soak-steady": "applied=370 requested=333 noop=89 refused=0",
    "soak-flood": "applied=0 requested=164 noop=836 refused=0",
    "soak-bundles": "applied=0 requested=0 noop=1 refused=0",
    "soak-long-30m": "applied=0 requested=1 noop=2 refused=0",
    "soak-maxload-short": "applied=652 requested=1073 noop=75 refused=0",
    "soak-aggregate": "applied=0 requested=400 noop=0 refused=0",
}


def operator_abort(world, recorded):
    world.ports.abort_requested = lambda: world.clock.t >= 300


def unread_criterion(world, recorded):
    evidence = recorded.passing()
    del evidence["C8"]
    world.ports.source = Source(evidence)


@pytest.mark.parametrize("abort", [operator_abort, unread_criterion])
def test_an_aborted_run_cancels_the_open_jobs_of_each_load_it_started_after_its_final_export(
    world, recorded, abort
):
    abort(world, recorded)

    class Recording(Source):
        def collect(self, record=None):
            world.log.append(("export", record.final, world.clock.t))
            return super().collect(record)

    def cancel(name):
        world.log.append(("cancel", name, world.clock.t))
        return PRINTED[name]

    world.ports.source = Recording(world.ports.source.evidence)
    world.ports.cancel_open = cancel
    outcome = go(world)
    assert outcome.exit_code == runner.ABORTED
    started = [name for kind, name, _ in world.log if kind == "start"]
    final = world.log.index(("export", True, world.clock.t))
    assert all(kind != "stop" for kind, _, _ in world.log[final:])
    assert [(kind, name) for kind, name, _ in world.log[final + 1 :]] == [
        ("cancel", name) for name in started
    ]
    notes = [f"cancel of the open jobs of {name}: {PRINTED[name]}" for name in started]
    assert [n for n in outcome.notes if n.startswith("cancel of")][-len(started) :] == notes
    written = (world.folder.path / "soak-result.md").read_text()
    assert all(note in written for note in notes)


def test_an_abort_cancellation_that_fails_is_a_note_and_the_other_loads_are_still_cancelled(
    world,
):
    # What `cancel_open_jobs` raised when the dispatch API did not answer.
    refused = "load-test control exited 4: refused: 127.0.0.1:1 unreachable, is the cluster up"
    cancelled = []

    def cancel(name):
        if name == "soak-flood":
            raise RuntimeError(refused)
        cancelled.append(name)
        return PRINTED[name]

    world.ports.abort_requested = lambda: world.clock.t >= 300
    world.ports.cancel_open = cancel
    outcome = go(world)
    assert outcome.exit_code == runner.ABORTED
    assert cancelled == ["soak-steady", "soak-bundles", "soak-long-30m"]
    failed = "cancel of the open jobs of soak-flood failed: " + refused
    assert failed in outcome.notes
    assert failed in (world.folder.path / "soak-result.md").read_text()


def test_the_window_stop_is_planned_at_the_window_end():
    assert runner.window_stops((40 * HOUR, 46 * HOUR)) == [(46 * HOUR, "soak-maxload-short")]


def test_lock_holders_names_another_process_with_the_file_open_and_not_this_one(tmp_path):
    lock = tmp_path / "lock"
    lock.touch()
    held = lock.open()  # this process holds it too and is left out
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            f"import time; f = open({str(lock)!r}); print('x', flush=True); time.sleep(60)",
        ],
        stdout=subprocess.PIPE,
    )
    try:
        holder.stdout.readline()
        found = runner.lock_holders(lock)
        assert [line.split()[0] for line in found] == [str(holder.pid)]
        assert "time.sleep(60)" in found[0]
    finally:
        holder.kill()
        holder.wait()
        held.close()
    assert runner.lock_holders(lock) == []


def test_a_baseline_row_for_the_preset_and_host_class_is_what_accepts_a_run(tmp_path):
    table = tmp_path / "baselines.md"
    assert not runner.has_accepted_baseline("soak", "wsl-8c-20g", table)
    table.write_text(
        "| preset | host class | report |\n| --- | --- | --- |\n"
        "| ci | wsl-8c-20g | a.json |\n| soak | linux-4c-8g | b.json |\n"
    )
    assert not runner.has_accepted_baseline("soak", "wsl-8c-20g", table)
    table.write_text(table.read_text() + "| soak | wsl-8c-20g | c.json |\n")
    assert runner.has_accepted_baseline("soak", "wsl-8c-20g", table)


@pytest.fixture
def measured_host(tmp_path, monkeypatch):
    """A `baselines.md` row copied from a report's header, on the host that report measured."""
    header = MEASURED["header"]
    table = tmp_path / "baselines.md"
    table.write_text(
        "| preset | host class | report |\n| --- | --- | --- |\n"
        f"| soak | {header['host_class']} | {MEASURED_PATH.name} |\n"
    )
    monkeypatch.setattr(runner, "BASELINES", table)
    monkeypatch.setattr(preflight, "read_host", lambda: Host.model_validate(header["host"]))


def test_a_row_copied_from_a_report_lets_run_past_the_baseline_check_on_the_host_it_measured(
    tmp_path, monkeypatch, capsys, measured_host
):
    """The row of `baselines.md` is copied from a report's header, so `run` must look up the host
    class the reports write."""
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    # A pause template that cannot be read refuses the run after the baseline check, before any
    # cluster call.
    monkeypatch.setenv(runner.PATCH_TEMPLATE_ENV, str(tmp_path / "missing.json"))
    assert runner.main(["run"]) == runner.REFUSED
    refusal = capsys.readouterr().err
    assert "no accepted baseline" not in refusal
    missing = tmp_path / "missing.json"
    assert f"refused: the patch template {missing} is not a JSON job template" in refusal


def committed_template() -> dict:
    return json.loads(patch.TEMPLATE.read_text())


def test_run_hands_the_committed_template_and_its_bundle_to_the_pause_when_none_is_named(
    tmp_path, monkeypatch, measured_host
):
    monkeypatch.setenv("DSY_CHARACTERIZE_DATA", str(tmp_path / "data"))
    monkeypatch.delenv(runner.PATCH_TEMPLATE_ENV, raising=False)
    handed = []

    class Reached(Exception):
        """The first cluster call of the run."""

    def first_cluster_call(folder, stack, mode, resume):
        handed.append(resume)
        raise Reached

    monkeypatch.setattr(runner, "live_ports", first_cluster_call)
    with pytest.raises(Reached):
        runner.main(["run"])
    [resume] = handed
    assert resume.template == committed_template()
    assert patch.sources(resume.template) == {patch.reference(resume.bundle)["sha256"]}


def test_a_named_template_replaces_the_committed_one_and_brings_no_bundle_it_does_not_name(
    tmp_path,
):
    """An operator may resume with the job's own template, whose bundle the load already
    uploaded."""
    [shape] = load_preset(patch.LONG_PRESET).shapes
    own = build_template(shape, Sources().get(shape.bundle.name, 0)[1], False)
    named = tmp_path / "own.json"
    named.write_text(json.dumps(own))
    resume = runner.resume_patch({runner.PATCH_TEMPLATE_ENV: str(named)})
    assert resume.template == own
    assert resume.bundle is None


def test_a_committed_template_of_an_older_library_refuses_the_run(tmp_path, monkeypatch):
    files = workload_bundle.files(patch.VARIANT, workload_bundle.CHECKPOINT_FORMATS)
    files["dsy_workloads/paced_sim.py"] += b"\n# an edit after the template was written\n"
    older = workload_bundle.pack(tmp_path / "older", files).read_bytes()
    stale = tmp_path / "patch-template.json"
    stale.write_text(json.dumps(patch.build(older)))
    monkeypatch.setattr(patch, "TEMPLATE", stale)
    with pytest.raises(runner.PatchRefused, match="no longer builds; write it again with"):
        runner.resume_patch({})


def test_the_soak_result_carries_the_host_class_of_a_report_measured_on_the_same_host(world):
    host = Host.model_validate(MEASURED["header"]["host"])
    world.ports.preflight = lambda: preflight.Result(host, "warm", [])
    go(world)
    document = json.loads((world.folder.path / "soak-result.json").read_text())
    assert document["header"]["host_class"] == MEASURED["header"]["host_class"]


class S3:
    def __init__(self):
        self.calls, self.objects = [], {}

    def create_bucket(self, **kw):
        self.calls.append(("create_bucket", kw["Bucket"]))

    def put_bucket_lifecycle_configuration(self, **kw):
        self.calls.append(("rule", kw["LifecycleConfiguration"]["Rules"][0]["Expiration"]))

    def put_object(self, **kw):
        self.objects[kw["Key"]] = True

    def list_objects_v2(self, **kw):
        keys = [k for k in self.objects if k.startswith(kw.get("Prefix", ""))]
        return {"KeyCount": len(keys), "Contents": [{"Key": k} for k in keys]}

    def delete_object(self, **kw):
        del self.objects[kw["Key"]]

    def delete_bucket(self, **kw):
        self.calls.append(("delete_bucket", kw["Bucket"]))


def test_the_scratch_bucket_arms_a_one_day_rule_and_reports_what_each_hour_sees():
    s3 = S3()
    bucket = runner.ScratchBucket(s3)
    bucket.begin()
    assert s3.calls == [("create_bucket", "dsy-soakcheck"), ("rule", {"Days": 1})]
    assert bucket.observe(27) == "present, not yet due"
    assert bucket.observe(50) == "not observed: still present"
    del s3.objects["expiry-probe"]
    assert bucket.observe(50) == "the object has expired"
    bucket.end()
    assert s3.calls[-1] == ("delete_bucket", "dsy-soakcheck")


def test_scratch_bucket_needs_the_admin_credentials_in_the_environment():
    assert runner.scratch_bucket({}) is None


def run_script(*args, env=None):
    base = {k: v for k, v in os.environ.items() if not k.startswith("DSY_")}
    return subprocess.run(
        [shutil.which("bash"), "scripts/soak.sh", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**base, **(env or {})},
        timeout=300,
    )


def test_the_script_exits_2_on_a_word_it_does_not_know():
    done = run_script("weekend")
    assert done.returncode == 2
    assert done.stderr.startswith("usage: soak.sh")


def test_the_weekend_run_is_refused_without_an_accepted_baseline_naming_it(
    tmp_path, monkeypatch, capsys
):
    """Reads a table of its own, because the committed `baselines.md` accepts the hosts measured so
    far and a run accepted on such a host would start the weekend soak on the live cluster."""
    table = tmp_path / "docs/characterization/baselines.md"
    table.parent.mkdir(parents=True)
    table.write_text("| Preset | Host class | Reports |\n| --- | --- | --- |\n")
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "BASELINES", table)
    monkeypatch.setattr(preflight, "read_host", lambda: HOST)
    # A run past the baseline check refuses at the unreadable pause template, before a cluster call.
    monkeypatch.setenv(runner.PATCH_TEMPLATE_ENV, str(tmp_path / "missing.json"))
    assert runner.main(["run"]) == runner.REFUSED
    assert capsys.readouterr().err == (
        "refused: no accepted baseline for preset soak and host class wsl-8c-20g "
        "in docs/characterization/baselines.md\n"
    )


def test_a_child_that_inherited_the_lock_is_not_named_beside_its_parent(tmp_path):
    lock = tmp_path / "lock"
    lock.touch()
    script = (
        f"import subprocess, sys, time; f = open({str(lock)!r});"
        "c = subprocess.Popen(['sleep', '60'], close_fds=False);"
        "print(c.pid, flush=True); time.sleep(60)"
    )
    parent = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE)
    try:
        child = int(parent.stdout.readline())
        found = runner.lock_holders(lock)
        assert [line.split()[0] for line in found] == [str(parent.pid)], (found, child)
    finally:
        parent.kill()
        parent.wait()
        subprocess.run(["kill", str(child)], check=False)


class PausingJobs:
    """The long job as the platform shows it: a seeded fault pauses it `pause_after_s` into the
    run, its slot frees 30 s later, and it runs again 90 s after the patched resume."""

    def __init__(self, clock, pause_after_s, never_pauses=False):
        self.clock, self.pause_at, self.never = clock, pause_after_s, never_pauses
        self.resumed_at = None
        self.sent = 0

    def view(self, job_id):
        t = self.clock.t
        if self.resumed_at is not None:
            up = t >= self.resumed_at + 90
            return ps.JobView(ps.RUNNING if up else ps.PAUSED, 1 if up else 0)
        if self.never or t < self.pause_at:
            return ps.JobView(ps.RUNNING, 1)
        return ps.JobView(ps.PAUSED, 1 if t < self.pause_at + 30 else 0)

    def resume_patched(self, job_id):
        self.sent += 1
        self.resumed_at = self.clock.t
        return "resumed"

    def admitted_ahead(self, job_class, since_s, until_s):
        return []


def with_pause(world, seed=5, **kw):
    table = tt.generate(seed)
    plan = ps.plan(seed, table)
    jobs = PausingJobs(world.clock, plan.at_s + 10, **kw)
    world.ports.jobs, world.ports.long_job_id = jobs, lambda: "long-1"
    return plan, jobs


def test_a_full_run_pauses_the_long_job_once_inside_its_plan_and_hands_c14_the_record(
    world, check_baseline
):
    plan, jobs = with_pause(world)
    outcome = go(world, runner.MODES["run"])
    record = json.loads((world.folder.path / "pause.json").read_text())
    assert jobs.sent == 1
    assert record["job_id"] == "long-1"
    assert plan.at_s <= record["paused_at_s"] <= plan.at_s + 2 * runner.TICK_S
    assert record["resumed_at_s"] - record["resume_requested_at_s"] == 90
    assert record["slot_released_at_s"] <= record["resume_requested_at_s"]
    assert json.loads((world.folder.path / "pause-plan.json").read_text())["at_s"] == plan.at_s
    document = json.loads((world.folder.path / "soak-result.json").read_text())
    assert document["criteria"]["C14"]["verdict"] == "pass"
    assert document["criteria"]["C14"]["value"] == 0.75  # 90 s over the 120 s catalogue bound
    assert outcome.exit_code == runner.COMPLETED
    accepted(world.folder.path / "soak-result.json", check_baseline, "soak")


def test_the_pause_leaves_every_disruption_on_its_time_and_marks_its_steps(world):
    with_pause(world)
    go(world, runner.MODES["run"])
    table = tt.generate(5)
    assert [t for _, _, t in world.fired][:3] == [e.at_s for e in table.entries][:3]
    marks = world.cluster.annotations
    assert any(m == "pause long-1: resumed" for m in marks)


def test_a_rehearsal_and_a_run_with_no_jobs_port_do_not_pause(world):
    go(world)
    assert not (world.folder.path / "pause.json").exists()
    assert not (world.folder.path / "pause-plan.json").exists()


def recording_faults(world) -> dict[str, float | None]:
    """The fault each preset was started with, by preset name."""
    faults = {}

    def start(name, fault_in_s):
        faults[name] = fault_in_s
        return StubLoad(name, world.clock, world.log)

    world.ports.start_load = start
    return faults


def test_a_full_run_starts_the_60_hour_job_with_the_fault_at_the_planned_pause(world):
    plan, _ = with_pause(world)
    faults = recording_faults(world)
    go(world, runner.MODES["run"])
    # The 60 h preset starts with the run, so the fault is the plan's second from its start.
    assert faults[runner.LONG_PRESET] == plan.at_s
    assert [name for name, f in faults.items() if f is not None] == [runner.LONG_PRESET]


def test_a_full_run_that_pauses_nothing_starts_the_60_hour_job_without_the_fault(world):
    faults = recording_faults(world)
    go(world, runner.MODES["run"])
    assert faults[runner.LONG_PRESET] is None


def test_a_preset_with_the_fault_starts_through_the_fault_entry_at_its_wall_clock_second(
    tmp_path, monkeypatch
):
    started = []

    class Process:
        def poll(self):
            return None

    monkeypatch.setattr(
        runner.subprocess, "Popen", lambda argv, **kw: started.append(argv) or Process()
    )
    runs = tmp_path / "run-1"
    runs.mkdir()
    runner.start_dsy_load(runner.LONG_PRESET, runs, 3600.4, clock=lambda: 1_797_000_000.3)
    runner.start_dsy_load("soak-steady", runs)
    presets = ROOT / "packages/loadgen/src/dsy_loadgen/presets"
    assert started == [
        [
            *(sys.executable, "-m", "dsy_characterize.soak.fault", "--fail-at", "1797003601"),
            *(str(presets / "soak-long-60h.yaml"), "--run-id", "run-1-soak-long-60h"),
        ],
        ["dsy-load", "run", str(presets / "soak-steady.yaml"), "--run-id", "run-1-soak-steady"],
    ]


def test_a_job_that_never_pauses_aborts_the_run_with_the_pause_as_its_cause(world):
    with_pause(world, never_pauses=True)
    outcome = go(world, runner.MODES["run"])
    document = json.loads((world.folder.path / "soak-result.json").read_text())
    assert outcome.exit_code == runner.ABORTED
    assert document["abort"]["cause"] == "infrastructure"
    assert document["abort"]["evidence"][0].startswith("pause: long-1 did not pause within 900 s")
    assert not (world.folder.path / "pause.json").exists()


def test_export_recomputes_c14_from_the_pause_record_of_the_folder(world, recorded):
    with_pause(world)
    go(world, runner.MODES["run"])
    evidence = recorded.passing()
    evidence["C14"] = {k: v for k, v in evidence["C14"].items() if k != "pause"}
    export.write_evidence(world.folder.path, evidence)
    assert runner.recompute(world.folder.path) == runner.COMPLETED
    document = json.loads((world.folder.path / "soak-result.json").read_text())
    assert export.verdicts(document)["C14"] == "pass"


def kubectl_with(replicas: dict[str, int]):
    """A kubectl that serves the worker Deployments at `replicas` and records every other call."""
    calls: list[list[str]] = []

    def run(command, **_):
        if "get" in command:
            items = [
                {
                    "metadata": {"name": name, "labels": {runner.WORKER_LABEL: name}},
                    "spec": {"replicas": count},
                }
                for name, count in replicas.items()
            ]
            return SimpleNamespace(returncode=0, stdout=json.dumps({"items": items}), stderr="")
        calls.append(command[command.index("-n") + 2 :])
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    return run, calls


def test_the_soak_preset_gives_the_simulate_pool_two_pods_and_the_others_one():
    assert runner.preset_replicas("soak") == {
        "compile-worker": 1,
        "simulate-worker": 2,
        "aggregate-worker": 1,
    }


def test_a_pool_left_at_one_pod_by_a_characterization_sweep_is_scaled_back_before_the_run():
    run, calls = kubectl_with({"compile-worker": 1, "simulate-worker": 1, "aggregate-worker": 1})
    changed = runner.restore_replicas(run, "soak")
    assert changed == ["simulate-worker 1 -> 2"]
    assert [c[:3] for c in calls] == [
        ["scale", "deployment/simulate-worker", "--replicas=2"],
        ["rollout", "status", "deployment/simulate-worker"],
    ]


def test_pools_already_at_the_preset_counts_are_left_alone():
    run, calls = kubectl_with({"compile-worker": 1, "simulate-worker": 2, "aggregate-worker": 1})
    assert runner.restore_replicas(run, "soak") == []
    assert calls == []


def test_a_second_run_of_the_same_mode_commit_and_day_is_numbered_not_collided():
    first = runner.header_for(COMPRESSED, "a" * 40, "wsl-8c-23g", date(2026, 12, 12)).run_id
    second = runner.header_for(COMPRESSED, "a" * 40, "wsl-8c-23g", date(2026, 12, 12), 2).run_id
    assert (first, second) == (
        f"2026-12-12-soak-aaaaaaaa-{COMPRESSED.name}",
        f"2026-12-12-soak-aaaaaaaa-{COMPRESSED.name}-2",
    )


def test_the_result_carries_the_run_id_of_its_folder(world):
    go(world)
    assert (
        json.loads((world.folder.path / "soak-result.json").read_text())["header"]["run_id"]
        == "run-1"
    )
