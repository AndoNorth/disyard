"""Which previous report a comparison is refused for.

Intent: issue R.3 (#1044) - a previous report of another host class is refused with a message
naming both classes, and a rehearsal report is refused. The rules of the other refusals are those
of contracts/baseline/README.md.
"""

import pytest
from dsy_characterize.report.compare import ComparisonRefused, compare


def test_another_host_class_names_both_classes(baseline):
    other = baseline.model_copy(
        update={"header": baseline.header.model_copy(update={"host_class": "mac-10c-32g"})}
    )
    with pytest.raises(ComparisonRefused) as refused:
        compare(baseline, other)
    assert "mac-10c-32g" in str(refused.value) and "wsl-8c-19g" in str(refused.value)


def test_a_rehearsal_report_is_refused(baseline):
    header = baseline.header.model_copy(update={"rehearsal": True})
    rehearsal = baseline.model_copy(update={"kind": "rehearsal", "header": header})
    with pytest.raises(ComparisonRefused, match="rehearsal"):
        compare(baseline, rehearsal)


@pytest.mark.parametrize(
    ("update", "words"),
    [
        ({"preset": "ci"}, "preset ci"),
        ({"point": "latency"}, "point latency"),
    ],
)
def test_another_preset_or_point_is_refused(baseline, update, words):
    other = baseline.model_copy(update={"header": baseline.header.model_copy(update=update)})
    with pytest.raises(ComparisonRefused, match=words):
        compare(baseline, other)


def test_a_failure_report_is_refused(baseline):
    failure = baseline.model_copy(update={"kind": "failure"})
    with pytest.raises(ComparisonRefused, match="failure report"):
        compare(baseline, failure)


def test_a_previous_p50_of_zero_has_no_delta(baseline):
    zero = baseline.measurements[0].model_copy(update={"min": 0, "p50": 0})
    previous = baseline.model_copy(update={"measurements": [zero, *baseline.measurements[1:]]})
    names = [d.name for d in compare(baseline, previous).deltas]
    assert baseline.measurements[0].name not in names
