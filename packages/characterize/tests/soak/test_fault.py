"""Intent: during a full soak run the seeded fault reaches the 60 h job after a checkpoint and
pauses it, so the deliberate pause can resume the job with the committed patch template. The
job's bundle is the load's own with paced_sim raising at the planned instant: the guest writes
checkpoints, raises at that instant, and its retry from the last checkpoint raises again before it
writes another, so the job pauses with that checkpoint kept. `dsy-load run` with the faulted
sources uploads that bundle and submits the job on it."""

import io
import json
import tarfile
import types
from pathlib import Path

import pytest
import yaml
from dsy_characterize.soak import fault, patch
from dsy_characterize.soak.scenario import load
from dsy_loadgen.client import Sources
from dsy_loadgen.ledger import RunDir, read
from dsy_loadgen.testing import FakeApi

ROOT = Path(__file__).resolve().parents[4]
PRESET = ROOT / "packages/loadgen/src/dsy_loadgen/presets/soak-long-60h.yaml"
# A run started at this second of the wall clock reaches the fault after 300 real seconds.
START_S = 1_797_000_000
FAULT_S = START_S + 300
ARGS = {"sim_seconds": 6000, "pace": 10, "duty_pct": 2, "heartbeat_every": 10}
INTERVAL_S = 60


def files_of(data: bytes) -> dict[str, bytes]:
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        return {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()}


def faulted_bundle() -> bytes:
    [shape] = load(patch.LONG_PRESET).shapes
    return fault.FaultedSources(FAULT_S).get(shape.bundle.name, 0)[0]


class Wall:
    """The guest's clocks from `start_s` of the wall clock: the monotonic clock that its sleeps
    move, and the wall clock the fault reads, which moves with it."""

    def __init__(self, start_s: int):
        self.start_s, self.now = start_s, 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def time(self) -> float:
        return self.start_s + self.now


def run_guest(source: bytes, base: Path, wall: Wall, resume: Path | None = None) -> None:
    """Runs the paced_sim of `source` on `wall`, checkpointing into base/ckpt."""
    module = types.ModuleType("dsy_workloads.paced_sim_under_test")
    module.__package__ = "dsy_workloads"
    exec(compile(source, "paced_sim_under_test", "exec"), module.__dict__)
    module.time = wall
    (base / "ckpt").mkdir(parents=True)
    (base / "out").mkdir()
    module.paced_sim(
        7,
        ARGS,
        base / "out",
        interval_s=INTERVAL_S,
        ckpt=str(base / "ckpt"),
        resume=str(resume or base / "no-resume"),
        clock=wall.monotonic,
        sleep=wall.sleep,
    )


def checkpoints(stderr: str) -> list[dict]:
    return [
        json.loads(line.removeprefix("CHECKPOINT "))
        for line in stderr.splitlines()
        if line.startswith("CHECKPOINT ")
    ]


def test_the_faulted_guest_raises_at_the_planned_instant_after_its_checkpoints(tmp_path, capsys):
    source = files_of(faulted_bundle())[fault.MODULE]
    wall = Wall(START_S)
    with pytest.raises(RuntimeError, match=fault.MESSAGE):
        run_guest(source, tmp_path / "first", wall)
    written = checkpoints(capsys.readouterr().err)
    assert wall.time() == FAULT_S
    # A checkpoint each minute up to the fault 300 s in, the last at simulated second 3000.
    assert [c["sequence"] for c in written] == [1, 2, 3, 4, 5]
    assert written[-1]["progress"] == 3000 / ARGS["sim_seconds"]


def test_the_retry_from_the_last_checkpoint_raises_before_it_writes_another(tmp_path, capsys):
    source = files_of(faulted_bundle())[fault.MODULE]
    with pytest.raises(RuntimeError, match=fault.MESSAGE):
        run_guest(source, tmp_path / "first", Wall(START_S))
    capsys.readouterr()
    retry = Wall(FAULT_S + 60)
    with pytest.raises(RuntimeError, match=fault.MESSAGE):
        run_guest(source, tmp_path / "retry", retry, resume=tmp_path / "first/ckpt")
    assert checkpoints(capsys.readouterr().err) == []
    assert retry.now == 0


def test_the_faulted_bundle_is_the_load_bundle_with_only_paced_sim_changed():
    [shape] = load(patch.LONG_PRESET).shapes
    plain = files_of(Sources().get(shape.bundle.name, 0)[0])
    faulted = files_of(faulted_bundle())
    assert faulted.keys() == plain.keys()
    assert [name for name in plain if plain[name] != faulted[name]] == [fault.MODULE]


def test_an_edit_of_a_module_that_lost_its_anchor_is_refused():
    with pytest.raises(ValueError, match="no longer holds"):
        fault.fail_at({fault.MODULE: b"nothing to anchor on\n"}, FAULT_S)


def test_the_fault_entry_submits_the_60_hour_job_on_the_faulted_bundle(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path / "state"))
    # The preset with its observers off, so the run reaches for no cluster's Prometheus or Grafana.
    preset = yaml.safe_load(PRESET.read_text())
    preset["observers"] = {"prometheus": {"mode": "off"}, "grafana": {"mode": "off"}}
    unobserved = tmp_path / PRESET.name
    unobserved.write_text(yaml.safe_dump(preset))
    with FakeApi(tenants=("long",)) as api:
        argv = ["--fail-at", str(FAULT_S), str(unobserved), "--run-id", "soak-long"]
        argv += ["--endpoint", api.dispatch_endpoint, "--control-endpoint", api.control_endpoint]
        assert fault.main(argv) == 0
        [request] = [x for x in read(RunDir("soak-long").ledger)[0] if x.kind == "request"]
        [source] = request.source_sha256
        stored = api.store.get(patch.reference(faulted_bundle())["uri"])
    assert source == patch.reference(faulted_bundle())["sha256"]
    assert stored == faulted_bundle()
