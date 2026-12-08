"""The Markdown of a report and the comparison it shows.

Intent: a worked report with two measurements of known percentiles renders
each number, and a comparison shows a delta of +8 percent computed from the two inputs.
"""

from dsy_characterize.model import Measurement
from dsy_characterize.report.compare import compare
from dsy_characterize.report.render import render, report_name


def measurement(name: str, p50: float, p90: float, p99: float, top: float) -> Measurement:
    return Measurement(
        name=name, unit="s", n=2000, warmup_discarded=50, min=1.0, p50=p50, p90=p90, p99=p99,
        max=top, mean=p50, stdev=0.5, query=f"ledger:{name}",
    )  # fmt: skip


def worked(baseline, p50: float):
    first = measurement("end_to_end_s", p50, 60.0, 70.0, 80.0)
    second = measurement("admission_wait_s", 0.4, 1.9, 3.25, 4.5)
    return baseline.model_copy(update={"measurements": [first, second], "comparison": None})


def test_every_percentile_of_every_measurement_is_in_the_markdown(baseline):
    text = render(worked(baseline, 50.0))
    row = "| end_to_end_s | s | 2000 | 50 | 60 | 70 | 80 | `ledger:end_to_end_s` |"
    other = "| admission_wait_s | s | 2000 | 0.4 | 1.9 | 3.25 | 4.5 | `ledger:admission_wait_s` |"
    assert row in text and other in text


def test_a_p50_of_54_against_50_shows_a_change_of_plus_8_percent(baseline):
    previous = worked(baseline, 50.0)
    current = worked(baseline, 54.0)
    comparison = compare(current, previous)
    assert [(d.name, d.delta_pct) for d in comparison.deltas] == [
        ("end_to_end_s", 8.0),
        ("admission_wait_s", 0.0),
    ]
    text = render(current.model_copy(update={"comparison": comparison}))
    assert "| end_to_end_s | +8% |" in text
    assert "| admission_wait_s | 0% |" in text
    assert previous.header.run_id in text


def test_the_header_repeats_flags_and_invariants_are_in_the_markdown(baseline):
    text = render(baseline)
    for fact in [
        "`cpu_oversubscribed`",
        "wsl-8c-19g",
        "3 run(s), median run 2, spread 4%.",
        "No job lost: yes.",
        baseline.header.git_sha,
    ]:
        assert fact in text


def test_node_size_rows_show_a_limit_and_a_reason(baseline, load_report):
    rows = load_report("valid/node-size-rows-single-run.json")
    text = render(rows)
    for row in rows.rows:
        assert f"| {row.variant} | {row.result} |" in text
    assert (
        "| temporal default keys, 2 GiB | stalled | 32.4 | 2048 | 5120 "
        "| temporal: memory_stall | - |" in text
    )
    assert "the host had no time for an optional row |" in text
    assert "## Node-size rows" in text and "## Node-size rows" not in render(baseline)


def test_a_pipe_or_newline_in_a_query_does_not_split_its_row(baseline):
    first = baseline.measurements[0].model_copy(update={"query": 'rate(x{a=~"b|c"}[1m])\nsum'})
    text = render(baseline.model_copy(update={"measurements": [first]}))
    line = next(x for x in text.splitlines() if x.startswith("| end_to_end_s"))
    assert line.endswith('`rate(x{a=~"b\\|c"}[1m]) sum` |')


def test_the_file_name_is_date_preset_point_and_the_start_of_the_sha(baseline):
    assert report_name(baseline) == "2026-12-05-soak-throughput-80761b68"
