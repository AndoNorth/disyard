"""`python -m dsy_characterize.report`: the order of refusals, the run folder and the annotations.

Intent: the run takes its start and end as Grafana annotations tagged `characterize`,
every API call is preceded by a `/readyz` check, and the raw data stays outside the repository.
The cluster, Grafana and the preflight are stand-ins here; the recipe test runs the real script.
"""

import json
import re
import subprocess

import pytest
from dsy_characterize.harness import preflight
from dsy_characterize.model import Host, Measurement
from dsy_characterize.registry import REGISTRY, Point, register_stub
from dsy_characterize.report import layout, runner
from dsy_loadgen.http import HttpError
from dsy_loadgen.observe import Unavailable

MEASUREMENT = Measurement(
    name="jobs_per_s", unit="1/s", n=3, warmup_discarded=1, min=1, p50=2, p90=3, p99=3,
    max=3, mean=2, stdev=0.8, query="ledger:completed",
)  # fmt: skip


HOST = Host(cpu_model="cpu", cores=8, ram_mib=20002, kernel="6.6-microsoft", wsl=True)


class Annotations:
    def __init__(self, fail: bool = False):
        self.calls: list[tuple[str, list[str], float]] = []
        self.fail = fail

    def annotate(self, text, tags, at):
        if self.fail:
            raise Unavailable("grafana is down")
        self.calls.append((text, tags, at))


def passed(_preset: str) -> preflight.Result:
    return preflight.Result(host=HOST, cache_state="cold", findings=[])


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("DSY_CHARACTERIZE_DATA", str(tmp_path / "raw"))
    monkeypatch.delenv("DSY_LOAD_API", raising=False)
    return tmp_path / "raw"


@pytest.fixture
def point(monkeypatch):
    runs = []

    def run(ctx):
        runs.append(ctx)
        return {"completed": 3, "folder": str(ctx.data_dir)}

    fake = Point("fake", 0, run, lambda raw: [MEASUREMENT])
    monkeypatch.setitem(REGISTRY, "fake", fake)
    return runs


class Watch:
    """Stands in for `flags.Observer`, which reads the real host and Docker daemon: it writes the
    environment file of a quiet run, or the flags it is given."""

    def __init__(self, folder, flags=()):
        self.folder = folder
        self.flags = list(flags)

    def start(self):
        return self

    def stop(self):
        self.folder.write_json("environment.json", {"flags": self.flags})


def runs(data):
    """The folders of the runs of a point, apart from the folder of its summary."""
    return [f for f in data.iterdir() if not f.name.endswith("-summary")]


def go(argv, **kw):
    kw.setdefault("observe", lambda folder, preset, cores: Watch(folder))
    kw.setdefault("read_cache", lambda: 0)
    kw.setdefault("ready", lambda endpoint: None)
    kw.setdefault("run_preflight", passed)
    kw.setdefault("annotator", Annotations())
    return runner.main(argv, **kw)


def test_a_point_writes_its_run_folder_and_marks_its_start_and_end(data, point, capsys):
    ticks = iter([1000.0, 1000.0, 1500.0, 1500.0])
    annotations = Annotations()
    code = go(["fake", "--repeats", "1"], annotator=annotations, now=lambda: next(ticks))
    [folder] = runs(data)
    assert code == 0
    assert re.fullmatch(r"fake-\d{8}t\d{6}z-1", folder.name)
    assert json.loads((folder / "window.json").read_text()) == {
        "point": "fake", "start": 1000.0, "end": 1500.0,
    }  # fmt: skip
    assert json.loads((folder / "raw.json").read_text())["completed"] == 3
    assert json.loads((folder / "measurements.json").read_text())[0]["name"] == "jobs_per_s"
    assert annotations.calls == [
        ("fake start", ["characterize", "start"], 1000.0),
        ("fake end", ["characterize", "end"], 1500.0),
    ]
    assert point[0].data_dir == folder and point[0].repeats == 1
    assert str(folder) in capsys.readouterr().out


def test_the_run_id_is_one_a_report_header_accepts(data, point):
    from dsy_characterize.model import RunId
    from pydantic import TypeAdapter

    go(["fake", "--repeats", "1"])
    [folder] = runs(data)
    assert TypeAdapter(RunId).validate_python(folder.name) == folder.name


def test_each_repeat_is_its_own_folder_and_is_checked_for_readiness(data, point):
    checks = []
    assert go(["fake", "--repeats", "2"], ready=checks.append) == 0
    assert len(runs(data)) == 2
    assert len(checks) == 3  # once before the preflight, then before each repeat


def test_no_point_runs_every_registered_point(data, monkeypatch):
    seen = []
    for name in list(REGISTRY):
        monkeypatch.setitem(
            REGISTRY,
            name,
            Point(name, 0, lambda c, n=name: seen.append(n) or {}, lambda r: [MEASUREMENT]),
        )
    assert go(["--repeats", "1"]) == 0
    assert seen == sorted(REGISTRY)


def test_a_point_that_is_a_stub_exits_3_and_leaves_no_folder(data, capsys, monkeypatch):
    monkeypatch.setattr(runner, "REGISTRY", {"stubbed": register_stub("stubbed", owner=9999)})
    REGISTRY.pop("stubbed")
    assert go(["stubbed", "--repeats", "1"]) == 3
    assert capsys.readouterr().err == "not implemented: owned by #9999\n"
    assert list(data.iterdir()) == []


def test_a_cluster_that_is_not_ready_is_refused_naming_the_endpoint(data, point, capsys):
    def down(endpoint):
        raise HttpError(f"{endpoint} unreachable: connection refused")

    assert go(["fake"], ready=down) == 4
    assert "refused: 127.0.0.1:18081 unreachable" in capsys.readouterr().err
    assert not data.exists()


def test_a_cluster_that_stops_being_ready_between_repeats_stops_the_run(data, point):
    answers = iter([None, None])

    def flaky(endpoint):
        if next(answers, "down") == "down":
            raise HttpError(f"{endpoint} is not ready: /readyz answered 503")

    assert go(["fake", "--repeats", "3"], ready=flaky) == 4
    assert len(runs(data)) == 1


def test_a_cluster_that_goes_away_during_a_point_is_a_refusal_not_a_traceback(
    data, monkeypatch, capsys
):
    def lost(ctx):
        raise HttpError("127.0.0.1:18081 unreachable: connection reset")

    monkeypatch.setitem(REGISTRY, "fake", Point("fake", 0, lost, lambda raw: []))
    assert go(["fake", "--repeats", "1"]) == 4
    assert "refused: 127.0.0.1:18081 unreachable" in capsys.readouterr().err
    [folder] = runs(data)
    assert (folder / "preflight.json").is_file() and not (folder / "measurements.json").exists()


def test_the_preflight_reading_is_kept_in_the_run_folder_and_its_notes_are_printed(
    data, point, capsys
):
    host = HOST
    found = preflight.Result(
        host=host,
        cache_state="warm",
        findings=[
            preflight.Finding("sleep", "required_action", "the sleep setting is unreadable"),
            preflight.Finding("daemon-quiet", "ok", "quiet"),
        ],
    )
    assert go(["fake", "--repeats", "1"], run_preflight=lambda _: found, read_cache=lambda: 3) == 0
    [folder] = runs(data)
    kept = json.loads((folder / "preflight.json").read_text())
    assert kept["host"]["cores"] == 8 and kept["cache_state"] == "warm"
    assert kept["quiet_check"] == {"passed": True, "findings": []}
    assert [f["id"] for f in kept["findings"]] == ["sleep", "daemon-quiet"]
    err = capsys.readouterr().err
    assert "required action: sleep: the sleep setting is unreadable" in err
    assert "daemon-quiet" not in err


def test_a_failed_preflight_is_refused_with_its_findings(data, point, capsys):
    failing = preflight.Result(
        host=HOST,
        cache_state=None,
        findings=[preflight.Finding("smoke-green", "fail", "no green smoke is recorded")],
    )
    assert go(["fake"], run_preflight=lambda _: failing) == 4
    assert "refused: smoke-green: no green smoke is recorded" in capsys.readouterr().err
    assert not data.exists()


@pytest.mark.parametrize(
    "argv", [["nothing_here"], ["fake", "other"], ["--repeats", "0"], ["--bogus"], ["--repeats"]]
)
def test_usage_is_refused_before_anything_is_touched(argv, data, point, capsys):
    def untouched(endpoint):
        raise AssertionError("the cluster was asked")

    assert go(argv, ready=untouched) == 2
    assert "usage: characterize" in capsys.readouterr().err


def test_an_unknown_point_names_the_points_there_are(capsys):
    assert runner.main(["nothing_here"]) == 2
    err = capsys.readouterr().err
    assert "unknown point 'nothing_here'" in err and "throughput" in err


def test_a_data_directory_inside_the_working_copy_is_refused(monkeypatch, point):
    monkeypatch.setenv("DSY_CHARACTERIZE_DATA", str(layout.WORKING_COPY / "raw"))
    assert go(["fake"]) == 2
    assert not (layout.WORKING_COPY / "raw").exists()


def test_a_grafana_that_is_down_is_a_warning_and_the_run_goes_on(data, point, capsys):
    assert go(["fake", "--repeats", "1"], annotator=Annotations(fail=True)) == 0
    assert "warning: no Grafana annotation: grafana is down" in capsys.readouterr().err


def status() -> str:
    return subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=layout.WORKING_COPY,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def test_the_working_copy_is_unchanged_by_a_run(data, point):
    before = status()
    assert go(["fake", "--repeats", "1"]) == 0
    assert list(data.iterdir()) and status() == before


def test_a_point_keeps_its_median_run_spread_and_flags_in_a_summary(data, monkeypatch, capsys):
    # p50 of the three runs is 100, 107 and 93: the median is run 1, the spread is 14 percent.
    values = iter([100.0, 107.0, 93.0])

    def measured(raw):
        return [MEASUREMENT.model_copy(update={"p50": raw["p50"]})]

    monkeypatch.setitem(
        REGISTRY,
        "fake",
        Point("fake", 0, lambda ctx: {"p50": next(values)}, measured),
    )
    flagged = iter([[], ["cpu_throttled"], []])
    code = go(["fake"], observe=lambda folder, preset, cores: Watch(folder, next(flagged)))
    [summary] = [f for f in data.iterdir() if f.name.endswith("-summary")]
    kept = json.loads((summary / "summary.json").read_text())
    assert code == 0
    assert kept["repeats"] == pytest.approx(
        {"runs": 3, "median_run": 1, "spread_pct": 14.0, "noisy": True}
    )
    assert kept["flags"] == ["cpu_throttled"]
    assert kept["median"][0]["p50"] == 100.0
    assert [r.rsplit("-", 1)[1] for r in kept["runs"]] == ["1", "2", "3"]
    assert "median run 1, spread 14.0% (noisy)" in capsys.readouterr().out


def test_a_single_repeat_is_summarized_as_single_run(data, point):
    assert go(["fake", "--repeats", "1"]) == 0
    [summary] = [f for f in data.iterdir() if f.name.endswith("-summary")]
    kept = json.loads((summary / "summary.json").read_text())
    assert kept["flags"] == ["single_run"] and kept["repeats"]["spread_pct"] == 0.0


def test_each_run_records_the_cache_state_it_started_with(data, point):
    # Compile-cache entries before the three runs: none, then the first run's, then more.
    entries = iter([0, 4, 9])
    assert go(["fake"], read_cache=lambda: next(entries)) == 0
    states = [
        json.loads((f / "preflight.json").read_text())["cache_state"] for f in sorted(runs(data))
    ]
    assert states == ["cold", "warm", "warm"]


def test_an_unreadable_cache_is_recorded_as_unknown_and_not_cold(data, point):
    assert go(["fake", "--repeats", "1"], read_cache=lambda: None) == 0
    [folder] = runs(data)
    assert json.loads((folder / "preflight.json").read_text())["cache_state"] is None


def test_the_run_window_excludes_the_observers_own_readings(data, point):
    # The observer reads the whole cluster at its start and end, so its readings must fall outside
    # the window the collector reads.
    events = []

    class Ordered(Watch):
        def start(self):
            events.append("observer start")
            return self

        def stop(self):
            events.append("observer stop")
            super().stop()

    def now():
        events.append("clock")
        return 1000.0 + len(events)

    assert go(["fake", "--repeats", "1"], observe=lambda f, p, c: Ordered(f), now=now) == 0
    # The first clock reading names the point's folders; the next two are the window.
    assert events == ["clock", "observer start", "clock", "clock", "observer stop"]
    [folder] = runs(data)
    window = json.loads((folder / "window.json").read_text())
    assert window["start"] < window["end"]
