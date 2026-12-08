"""Preflight refusals, from the desktop's readings (8 cores, 20,002 MiB, WSL2), one changed each.

Intent: H.1 of epic 16 - refuse a run, with the reason, for free disk below the budget, memory
below the preset, a retention shorter than the export interval of a 72 h run, a cluster that is not
ready and another container load; the doctor's output is read, not copied, and an unreadable sleep
setting is a required action, not a refusal.
"""

import dataclasses
import io
import json
import subprocess

import pytest
from dsy_characterize.harness import preflight
from dsy_characterize.harness.preflight import Probe, Sleep, evaluate
from dsy_characterize.model import Host

HOST = Host(
    cpu_model="AMD Ryzen 5 7500F 6-Core Processor",
    cores=8,
    ram_mib=20002,
    kernel="6.6.87.2-microsoft-standard-WSL2",
    wsl=True,
)
DOCTOR_OK = [
    {"id": "docker-engine", "status": "ok", "detail": "reachable"},
    {"id": "memory-vs-preset", "status": "ok", "detail": "host 20002 MiB >= preset soak 15104 MiB"},
]
H = 3600.0
PASSING = Probe(
    preset="soak",
    host=HOST,
    jobs=100_000,
    run_length_s=72 * H,
    export_interval_s=6 * H,
    disk_path="/home/ando/.local/share/dsy/soak",
    disk_free_mib=546_830,
    doctor=DOCTOR_OK,
    sleep=Sleep("never", "Windows sleep on AC power is set to never"),
    retention_s={"event": 336 * H, "dsy-results": 672 * H, "temporal": 24 * H},
    readyz="HTTP 200 OK",
    open_jobs=0,
    smoke_green_age_s=2 * H,
    other_load={"tarot_postgres": 0.8},
    cache_live_entries=0,
)


def failing_ids(probe: Probe) -> set[str]:
    return {f.id for f in evaluate(probe).failures}


def test_a_passing_host_exits_0_and_reads_the_cache_state():
    result = evaluate(PASSING)
    assert (result.exit_code, result.failures, result.cache_state) == (0, [], "cold")
    assert result.quiet_check.passed


@pytest.mark.parametrize(
    ("change", "finding", "reason"),
    [
        ({"disk_free_mib": 3000}, "disk-budget", "3000 MiB free"),
        ({"readyz": None}, "cluster-ready", "not ready"),
        ({"readyz": "HTTP 503 Service Unavailable"}, "cluster-ready", "503"),
        ({"open_jobs": 995}, "no-workload", "995 jobs are open"),
        ({"smoke_green_age_s": 25 * H}, "smoke-green", "25.0 h old"),
        ({"smoke_green_age_s": None}, "smoke-green", "no green smoke"),
        ({"other_load": {"open-webui": 140.0}}, "daemon-quiet", "open-webui 140%"),
        (
            {"retention_s": {"temporal": 4 * H}},
            "retention:temporal",
            "shorter than the export interval 6.0 h of a 72 h run",
        ),
        ({"sleep": Sleep("sleeps", "Windows sleeps after 1800 s on AC power")}, "sleep", "1800 s"),
    ],
)
def test_each_recorded_input_is_refused_with_its_reason(change, finding, reason):
    result = evaluate(dataclasses.replace(PASSING, **change))
    refusal = next(f for f in result.failures if f.id == finding)
    assert reason in refusal.detail
    assert result.exit_code == 4


def test_disk_budget_is_the_state_and_store_growth_of_the_jobs():
    # 35 KiB x 100,000 jobs is 3,418 MiB, and the object store adds 371 MiB.
    assert round(preflight.disk_budget_mib(100_000)) == 3789
    assert round(preflight.disk_budget_mib(200_000)) == 7578
    at_edge = dataclasses.replace(PASSING, disk_free_mib=preflight.disk_budget_mib(100_000) - 1)
    assert failing_ids(at_edge) == {"disk-budget"}


def test_an_unreadable_sleep_setting_is_a_required_action_and_not_a_refusal():
    result = evaluate(
        dataclasses.replace(
            PASSING, sleep=Sleep("unreadable", "powercfg.exe is not reachable from WSL")
        )
    )
    assert result.exit_code == 0
    assert [f.id for f in result.findings if f.status == "required_action"] == ["sleep"]


def test_a_not_quiet_cluster_marks_the_quiet_check_failed_and_names_the_finding():
    quiet = evaluate(dataclasses.replace(PASSING, open_jobs=3)).quiet_check
    assert not quiet.passed
    assert quiet.findings == ["no-workload: 3 jobs are open on the cluster, so it is not quiet"]


def test_a_doctor_failure_is_a_preflight_failure():
    doctor = [
        *DOCTOR_OK,
        {
            "id": "inotify-instances",
            "status": "fail",
            "detail": "fs.inotify.max_user_instances=128, need >= 512",
        },
    ]
    result = evaluate(dataclasses.replace(PASSING, doctor=doctor))
    assert [f.id for f in result.failures] == ["doctor:inotify-instances"]
    assert "need >= 512" in result.failures[0].detail
    assert failing_ids(dataclasses.replace(PASSING, doctor=None)) == {"doctor"}


def test_memory_below_the_preset_is_the_doctors_failure_and_refuses():
    doctor = [
        {
            "id": "memory-vs-preset",
            "status": "fail",
            "detail": "host 12000 MiB < preset soak 15104 MiB",
        }
    ]
    result = evaluate(dataclasses.replace(PASSING, doctor=doctor))
    assert [(f.id, f.detail) for f in result.failures] == [
        ("doctor:memory-vs-preset", doctor[0]["detail"])
    ]
    assert result.exit_code == 4


def test_the_doctors_own_output_is_read_and_a_real_doctor_failure_refuses(monkeypatch):
    direct = json.loads(
        subprocess.run(
            [str(preflight.ROOT / "scripts/doctor.sh"), "--json"], capture_output=True, text=True
        ).stdout
    )
    assert direct, "the doctor printed no rows"
    # Outside the flake shell the doctor itself fails in-dev-shell, which the preflight must carry.
    monkeypatch.delenv("IN_NIX_SHELL", raising=False)
    rows = preflight.read_doctor("soak")
    assert rows == [{"id": "in-dev-shell", "status": "fail", "detail": rows[0]["detail"]}]
    assert failing_ids(dataclasses.replace(PASSING, doctor=rows)) == {"doctor:in-dev-shell"}


def test_main_exits_4_and_names_the_finding_on_refusal_and_0_on_pass(monkeypatch, capsys):
    monkeypatch.setattr(
        preflight, "read_probe", lambda *a, **k: dataclasses.replace(PASSING, open_jobs=7)
    )
    assert preflight.main(["--preset", "soak"]) == 4
    captured = capsys.readouterr()
    assert "refused: no-workload: 7 jobs are open" in captured.err
    assert "host: AMD Ryzen 5 7500F" in captured.out

    monkeypatch.setattr(preflight, "read_probe", lambda *a, **k: PASSING)
    assert preflight.main(["--preset", "soak"]) == 0
    assert "preflight: passed" in capsys.readouterr().out


def test_an_idle_cluster_answers_an_empty_count_and_reads_as_zero_open_jobs(monkeypatch):
    # Observed on a soak cluster with no job: the visibility API answers {} for a count of zero.
    class Reply(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(preflight.urllib.request, "urlopen", lambda *a, **k: Reply(b"{}"))
    assert preflight.read_open_jobs() == 0
