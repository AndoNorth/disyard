"""The report shows expected beside observed, the bound and its inputs, the over flag and the links.

Intent: issue #1013, R.1 acceptance: a record with `rehearsal: true` is refused with a message that
names it.
"""

from pathlib import Path

import pytest
import yaml
from dsy_faults import report
from dsy_faults.report import ReportRefused
from dsy_faults.scenario import Record

VECTORS = Path(__file__).resolve().parents[3] / "contracts/scenario/vectors/record/valid"


def load(name: str) -> Record:
    return Record.model_validate(yaml.safe_load((VECTORS / name).read_text()))


def test_expected_sits_beside_observed_and_an_over_bound_is_flagged():
    text = report.render([load("pass-over-bound.yaml")])
    assert (
        "| a replacement attempt starts after the heartbeat timeout "
        "| a replacement attempt started 103 s after the kill |" in text
    )
    assert "Bound: 115 s, **over**" in text
    assert (
        "| heartbeat_s | 60 | no | contracts/temporal/pools.yaml pools.simulate.heartbeat_s |"
        in text
    )
    assert "| backoff_s | 10 | yes |" in text
    assert "Trace: <http://127.0.0.1:3000/explore>" in text
    assert "Dashboard: <http://127.0.0.1:3000/d/dsy>" in text


def test_a_broken_invariant_and_a_missing_link_read_plainly():
    text = report.render([load("fail-with-a-broken-invariant.yaml")])
    assert "BROKEN" in text
    assert "1 fail" in text


def test_a_rehearsal_record_is_refused_by_name():
    rehearsal = load("pass-within-bound.yaml").model_copy(update={"rehearsal": True})
    with pytest.raises(ReportRefused, match=rf"{rehearsal.id} is a rehearsal record"):
        report.render([rehearsal])


def test_the_command_refuses_a_rehearsal_record_with_exit_1(tmp_path, capsys):
    rehearsal = load("pass-within-bound.yaml").model_copy(update={"rehearsal": True})
    (tmp_path / f"{rehearsal.id}.json").write_text(rehearsal.model_dump_json())
    assert report.main([str(tmp_path)]) == 1
    assert "rehearsal" in capsys.readouterr().err
