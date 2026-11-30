"""`calibrate`: the ramp and the ceiling on scripted series, and the command against the null fake
and, for the cancel, against the fake with storage."""

import json
from collections import Counter

import pytest
from dsy_loadgen import calibrate
from dsy_loadgen.cli import main
from dsy_loadgen.ledger import RunDir
from dsy_loadgen.models import Calibrate, Sample
from dsy_loadgen.testing import FakeApi


def sample(offered, entries):
    return Sample(offered_per_s=offered, entries_per_s=entries, calls_per_s=entries / 100)


def capped(limit):
    """A client that achieves what it is offered up to `limit`."""
    return lambda offered: sample(offered, min(offered, limit))


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_LOAD_STATE", str(tmp_path / "state"))
    monkeypatch.setattr(calibrate, "STEP_S", 0.05)
    return tmp_path / "state"


def test_the_ramp_climbs_until_the_achieved_rate_stops_rising_then_holds_the_best():
    series = calibrate.ramp(capped(1000.0), 100.0)
    offered = [s.offered_per_s for s in series]
    assert offered[:3] == [100.0, 150.0, 225.0]
    climb = series[: -calibrate.PLATEAU_STEPS]
    assert climb[-1].entries_per_s == 1000.0 == climb[-2].entries_per_s
    assert {s.offered_per_s for s in series[-calibrate.PLATEAU_STEPS :]} == {1000.0}


def test_the_ceiling_is_not_above_the_mean_of_the_last_10_steps():
    achieved = [500, 900, 1300] + [1000, 1010, 990, 1000, 1000, 1020, 980, 1000, 1000, 1000]
    series = [sample(2000, a) for a in achieved]
    found = calibrate.ceiling(series)
    plateau = achieved[-calibrate.PLATEAU_STEPS :]
    assert found.entries_per_s <= sum(plateau) / len(plateau)
    assert found.entries_per_s < max(achieved)
    assert found.samples == len(achieved)
    assert found.series == series


def test_a_ramp_that_never_saturates_stops_at_the_top():
    series = calibrate.ramp(capped(10**9), 1000.0, top=4000.0)
    assert max(s.offered_per_s for s in series) == 4000.0


def test_calibrate_against_the_null_fake_prints_and_writes_the_ceiling(state, capsys):
    assert main(["calibrate", "--run-id", "c1", "--entries-per-call", "50"]) == 0
    out = capsys.readouterr().out
    assert "null: entries_per_s=" in out and "calls_per_s=" in out
    report = Calibrate.model_validate_json((RunDir("c1").path / "calibrate.json").read_bytes())
    assert report.api is None
    assert report.null.entries_per_s > 0 and report.null.calls_per_s > 0
    assert report.null.samples == len(report.null.series) >= calibrate.PLATEAU_STEPS
    assert report.host.cpu_count >= 1


def test_calibrate_api_cancels_every_batch_it_submitted(state, capsys):
    with FakeApi() as api:
        code = main(
            [
                "calibrate", "--api", "--run-id", "c2", "--entries-per-call", "20",
                "--endpoint", api.dispatch_endpoint, "--control-endpoint", api.control_endpoint,
            ]
        )  # fmt: skip
        assert code == 0
        statuses = Counter(job.status for job in api._jobs.values())
        assert api._jobs and set(statuses) == {"cancelled"}
        assert main(
            [
                "reconcile", "c2", "--endpoint", api.dispatch_endpoint,
                "--control-endpoint", api.control_endpoint,
            ]
        ) == 0  # fmt: skip
    report = json.loads((RunDir("c2").path / "calibrate.json").read_text())
    assert report["api"]["depth_read_s"] >= 0
    assert "api: entries_per_s=" in capsys.readouterr().out


def test_calibrate_api_refuses_when_the_api_is_not_ready(state):
    with FakeApi() as api:
        api.ready = False
        code = main(["calibrate", "--api", "--endpoint", api.dispatch_endpoint])
    assert code == 4
