"""The whole-platform row as a registered point.

Intent: DISY-60 `n2-window-row`: `just characterize nodesize-platform` replaces the N.2 stub with
one run of 16 hours; it runs only on the soak preset, once and not three times, and a bare
`just characterize` does not start it.
"""

import pytest
from dsy_characterize import REGISTRY, Context
from dsy_characterize.harness import preflight
from dsy_characterize.nodesize import point
from dsy_characterize.registry import Point, PointRefused
from dsy_characterize.report import runner
from platform_fakes import HOST


class Silent:
    """An annotator or observer that records nothing."""

    def annotate(self, *args):
        pass

    def start(self):
        pass

    def stop(self):
        pass


POD = {
    "metadata": {"name": "objectstore-0"},
    "spec": {
        "volumes": [
            {"name": "data", "persistentVolumeClaim": {"claimName": "data-objectstore-0"}},
            {"name": "identities", "secret": {"secretName": "s"}},
        ],
        "containers": [
            {
                "name": "store",
                "volumeMounts": [
                    {"name": "identities", "mountPath": "/etc/identities"},
                    {"name": "data", "mountPath": "/data"},
                ],
            },
            {"name": "admin", "volumeMounts": [{"name": "data", "mountPath": "/admin"}]},
        ],
    },
}


def test_the_point_is_registered_with_its_owner_and_one_repeat():
    registered = REGISTRY["nodesize-platform"]
    assert (registered.owner, registered.repeats) == (1050, 1)


def test_a_store_is_sized_at_the_first_persistent_volume_mount_of_its_pod():
    assert point.store_mount(POD) == ("store", "/data")
    with pytest.raises(ValueError, match="mounts no persistent volume"):
        point.store_mount({"metadata": {"name": "x"}, "spec": {"volumes": [], "containers": []}})


def test_du_kib_is_read_as_mib():
    assert point.parse_du_kib("941652\t/var/lib/postgresql/data\n") == pytest.approx(
        919.58, abs=0.01
    )


def test_the_row_refuses_a_preset_other_than_soak(tmp_path):
    ctx = Context(preset="ci", repeats=1, data_dir=tmp_path / "run")
    with pytest.raises(PointRefused, match="preset soak, not ci"):
        point.run(ctx)


def test_a_bare_characterize_leaves_out_a_point_with_fixed_repeats():
    chosen = runner.parse([]).points
    assert "nodesize-platform" not in chosen and "throughput" in chosen
    assert runner.parse(["nodesize-platform"]).points == ["nodesize-platform"]


def test_a_refused_point_is_exit_4_with_its_reason(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DSY_CHARACTERIZE_DATA", str(tmp_path))
    monkeypatch.setenv("DSY_PRESET", "soak")

    def refuse(ctx):
        raise PointRefused("preflight failed: disk: no room")

    monkeypatch.setitem(
        REGISTRY,
        "nodesize-platform",
        Point("nodesize-platform", 1050, refuse, lambda raw: [], 1),
    )
    code = runner.main(
        ["nodesize-platform"],
        annotator=Silent(),
        ready=lambda endpoint: None,
        run_preflight=lambda preset: preflight.Result(host=HOST, cache_state=None),
        observe=lambda folder, preset, cores: Silent(),
        read_cache=lambda: None,
    )
    assert code == runner.EXIT_REFUSED
    assert "refused: preflight failed: disk: no room" in capsys.readouterr().err


def test_the_reconcile_recovers_the_call_the_stop_cut_off_and_waits_only_when_clean():
    clean = point.reconcile_command("run-1", "dispatch:8080", wait=True)
    assert "--recover" in clean and "--wait" in clean
    assert clean[clean.index("--endpoint") + 1] == "dispatch:8080"
    aborted = point.reconcile_command("run-1", "dispatch:8080", wait=False)
    assert "--recover" in aborted and "--wait" not in aborted


def test_pod_memory_is_asked_of_the_platform_namespaces_and_never_the_observability_stack(
    monkeypatch,
):
    import contextlib

    import dsy_faults.alerts
    import dsy_obs.query

    asked = []
    monkeypatch.setattr(
        dsy_faults.alerts, "forwarded", lambda *a: contextlib.nullcontext("127.0.0.1:9090")
    )
    monkeypatch.setattr(
        dsy_obs.query,
        "prom",
        lambda address, expr: (
            asked.append(expr) or [{"metric": {"pod": "tempo-0"}, "value": [0, "1048576"]}]
        ),
    )
    assert point._memory_by_pod() == {"tempo-0": 1.0}
    assert 'namespace=~"dsy-(control|infra|workers|node-reader)"' in asked[0]
    assert "dsy-obs" not in asked[0]
