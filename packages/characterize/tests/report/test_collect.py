"""The collector turns the recorded Prometheus answers of the real burst-2k run into measurements.

Intent: the warm-up window is dropped and counted in `warmup_discarded`. The answers are
the exports of the load exit test's rerun, `rerun/data/prometheus/burst2k_*.json`; the window is the
run's own, from `burst_run_start` to `burst_reconcile_end` of `rerun/data/phases.txt`.
"""

import json
import math
from datetime import UTC, datetime
from pathlib import Path

import pytest
from dsy_characterize.model import Measurement
from dsy_characterize.report import collect
from dsy_characterize.report.collect import CollectError, Series, Window
from dsy_characterize.report.layout import RunFolder
from dsy_loadgen import ledger
from dsy_loadgen.models import ObservationLine

ROOT = Path(__file__).resolve().parents[4]
RERUN = ROOT / "docs/delivery/epics/21-load-cli-evidence/rerun/data"
# phases.txt: burst_run_start and burst_reconcile_end.
BURST = Window(start=1796212695, end=1796219292)
CPU = Series(
    "simulate_cpu_cores",
    "cores",
    'sum(rate(container_cpu_usage_seconds_total{pod=~"simulate-worker-.*",container!=""}[1m]))',
)


def recorded(name: str):
    document = json.loads((RERUN / f"prometheus/burst2k_{name}.json").read_text())

    def fetch(expr: str, start: float, end: float, step_s: int) -> list[dict]:
        assert expr == document["query"], "a recorded answer replays only its own query"
        return document["result"]

    return document, fetch


def test_the_warmup_window_is_dropped_and_counted():
    document, _ = recorded("simulate_cpu_cores")
    assert document["query"] == CPU.query
    m = collect.measure_series(CPU, document["result"], BURST)
    # 215 samples at a 30 s step, 214 up to the end of the run; four fall in the 120 s warm-up.
    assert (m.n, m.warmup_discarded) == (210, 4)
    assert m.min == pytest.approx(0.1000977999999994)
    assert m.max == pytest.approx(0.2502762725314593)
    assert m.mean == pytest.approx(0.2314391754136661)
    assert m.stdev == pytest.approx(0.03244597981259908)
    assert (m.p50, m.p90, m.p99) == pytest.approx(
        (0.24692626109837876, 0.2494459170460657, 0.25015404213082404)
    )
    assert m.query == CPU.query and m.unit == "cores"


def test_the_statistics_of_five_samples_are_worked_by_hand():
    answer = [{"metric": {}, "values": [[t, str(v)] for t, v in enumerate((3, 1, 5, 2, 4))]}]
    m = collect.measure_series(Series("x", "s", "q"), answer, Window(0, 4, 0))
    # Sorted 1..5: p50 is the 3rd value, p90 sits 0.6 of the way from 4 to 5, p99 0.96 of the way.
    assert (m.min, m.p50, m.p90, m.p99, m.max, m.mean) == pytest.approx((1, 3, 4.6, 4.96, 5, 3))
    assert m.stdev == pytest.approx(2**0.5)


def test_a_longer_warmup_drops_more_and_the_first_samples_do_not_count():
    document, _ = recorded("simulate_cpu_cores")
    first = float(document["result"][0]["values"][0][1])
    short = collect.measure_series(CPU, document["result"], Window(1796212695, 1796219292, 0))
    long = collect.measure_series(CPU, document["result"], Window(1796212695, 1796219292, 600))
    assert (short.n, short.warmup_discarded) == (214, 0)
    assert (long.n, long.warmup_discarded) == (194, 20)
    assert short.max >= first >= short.min
    assert short.n + short.warmup_discarded == long.n + long.warmup_discarded


def test_collect_reads_every_series_and_keeps_the_raw_answer(tmp_path):
    document, fetch = recorded("simulate_cpu_cores")
    folder = RunFolder(tmp_path, "burst-2k-1").create()
    [m] = collect.collect([CPU], BURST, fetch, folder)
    kept = json.loads((folder.path / "series/simulate_cpu_cores.json").read_text())
    assert kept["result"] == document["result"] and kept["query"] == CPU.query
    assert m.n == 210
    # The measurement is a valid member of a report: it validates through the model it ends up in.
    assert Measurement.model_validate(m.model_dump()) == m


def test_a_window_that_is_all_warmup_is_refused():
    document, _ = recorded("simulate_cpu_cores")
    with pytest.raises(CollectError, match="no finite sample after the 99999 s warm-up"):
        collect.measure_series(CPU, document["result"], Window(1796212695, 1796219292, 99999))


def test_stale_nan_samples_are_not_measured():
    answer = [{"metric": {}, "values": [[100, "NaN"], [130, "2"], [160, "NaN"], [190, "4"]]}]
    m = collect.measure_series(Series("x", "s", "q"), answer, Window(100, 200, 0))
    assert (m.n, m.min, m.max, m.mean) == (2, 2.0, 4.0, 3.0)
    only_nan = [{"metric": {}, "values": [[100, "NaN"]]}]
    with pytest.raises(CollectError, match="no finite sample"):
        collect.measure_series(Series("x", "s", "q"), only_nan, Window(100, 200, 0))


def test_a_query_with_several_series_is_refused():
    pool = [{"metric": {"pool": p}, "values": [[100, "1"]]} for p in ("simulate", "compile")]
    with pytest.raises(CollectError, match="returned 2 series"):
        collect.measure_series(Series("tasks", "1/s", "rate(x[2m])"), pool, Window(0, 200, 0))


def test_a_single_sample_has_no_spread():
    m = collect.measure_series(
        Series("x", "s", "q"), [{"metric": {}, "values": [[10, "7"]]}], Window(0, 20, 0)
    )
    assert (m.min, m.p50, m.p99, m.max, m.stdev) == (7, 7, 7, 7, 0)


def test_the_live_fetch_asks_for_the_window_as_a_subquery_pinned_to_its_end(monkeypatch):
    asked = []
    monkeypatch.setattr(
        "dsy_obs.query.prom", lambda address, expr: asked.append((address, expr)) or []
    )
    collect.live_fetch("http://127.0.0.1:9090")("up", 1000.0, 1600.0, 30)
    assert asked == [("http://127.0.0.1:9090", "(up)[600s:30s] @ 1600")]


def test_the_end_to_end_time_of_a_job_runs_from_its_acceptance_to_its_terminal_status():
    lines, truncated = ledger.read(RERUN / "pause-resume-ledger.jsonl")
    assert truncated is None
    # The one job of the recorded pause-resume run: accepted 14:37:54.868754, then succeeded
    # 14:43:36.426981 UTC.
    assert collect.ledger_end_to_end(lines) == [pytest.approx(341.558227)]
    m = collect.end_to_end_measurement(collect.ledger_end_to_end(lines))
    assert (m.name, m.unit, m.n, m.query) == (
        "job_end_to_end_seconds",
        "s",
        1,
        "ledger:end_to_end_seconds",
    )


def test_the_servers_times_win_over_the_times_the_tool_saw():
    lines, _ = ledger.read(RERUN / "pause-resume-ledger.jsonl")
    job = next(line for line in lines if line.kind == "observation" and line.name == "job")
    server = ObservationLine(
        kind="observation",
        ts=datetime(2026, 12, 2, 14, 43, 40, tzinfo=UTC),
        run_id=job.run_id,
        name="job",
        job_id=job.job_id,
        status="succeeded",
        created_at=datetime(2026, 12, 2, 14, 37, 50, tzinfo=UTC),
        terminal_at=datetime(2026, 12, 2, 14, 43, 30, tzinfo=UTC),
    )
    done = [line for line in lines if not (line.kind == "observation" and line.name == "job")]
    assert collect.ledger_end_to_end([*done, server]) == [340.0]


def test_a_job_that_ends_partial_has_an_end_to_end_time():
    lines, _ = ledger.read(RERUN / "pause-resume-ledger.jsonl")
    job = next(line for line in lines if line.kind == "observation" and line.status == "succeeded")
    partial = job.model_copy(update={"status": "partial"})
    done = [line for line in lines if line is not job]
    assert collect.ledger_end_to_end([*done, partial]) == [pytest.approx(341.558227)]


def test_a_ledger_with_no_finished_job_has_no_measurement():
    with pytest.raises(CollectError, match="no job with an acceptance and a terminal status"):
        collect.end_to_end_measurement(collect.ledger_end_to_end([]))


def test_the_sampler_writes_an_entry_and_an_exit_counter_and_names_an_unreadable_container(
    tmp_path,
):
    from dsy_characterize.harness.cgroup import CgroupError

    def read(container: str) -> dict[str, int]:
        if container == "gone":
            raise CgroupError("docker exec gone failed")
        return {"low": 0, "high": 0, "max": 5, "oom": 0, "oom_kill": 0}

    folder = RunFolder(tmp_path, "mem-1").create()
    with collect.MemorySampler(folder, ["dsy-worker", "gone"], interval_s=3600, read=read):
        pass
    lines = [json.loads(x) for x in (folder.path / "memory_events.jsonl").read_text().splitlines()]
    assert [(x["container"], "error" in x) for x in lines] == [
        ("dsy-worker", False),
        ("gone", True),
        ("dsy-worker", False),
        ("gone", True),
    ]
    assert lines[0]["events"]["max"] == 5 and "docker exec gone failed" in lines[1]["error"]
    assert all(math.isfinite(x["t"]) for x in lines)
