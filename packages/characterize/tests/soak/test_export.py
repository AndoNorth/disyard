"""Intent: the evidence of a soak run becomes a result that `contracts/baseline/check.sh --as soak`
accepts, with a verdict for each of the 15 criteria and an abort for one whose evidence is missing
or unreadable (spec 24, Q.1), and it can be recomputed from the saved evidence alone."""

import json
from datetime import date

import pytest
from dsy_characterize.soak import export, runner

HEADER = export.Header(
    run_id="2026-12-11-soak-aaaaaaaa-shakedown",
    day=date(2026, 12, 11),
    git_sha="a" * 40,
    preset="soak",
    host_class="wsl-8c-20g",
    rehearsal=True,
    duration_s=1800,
)


def document(evidence, abort=(), explained=False):
    outcomes, gaps = export.compute(evidence)
    return export.result_document(HEADER, outcomes, [*abort, *gaps], explained), gaps


def accepted(tmp_path, check_baseline, doc):
    path = tmp_path / "soak-result.json"
    path.write_text(json.dumps(doc))
    done = check_baseline(path, "soak")
    assert done.returncode == 0, done.stderr


def test_the_fifteen_passing_fixtures_give_a_result_that_passes_the_contract(
    tmp_path, check_baseline, recorded
):
    doc, gaps = document(recorded.passing())
    assert gaps == []
    assert set(export.verdicts(doc).values()) == {"pass"}
    assert list(doc["criteria"]) == [f"C{n}" for n in range(1, 16)]
    accepted(tmp_path, check_baseline, doc)


def test_a_criterion_with_no_evidence_is_an_abort_named_in_the_abort_evidence(
    tmp_path, check_baseline, recorded
):
    evidence = recorded.passing()
    del evidence["C5"]
    doc, gaps = document(evidence)
    assert export.verdicts(doc)["C5"] == "abort"
    assert doc["abort"] == {
        "cause": "infrastructure",
        "evidence": ["C5: no evidence was collected"],
    }
    accepted(tmp_path, check_baseline, doc)


def test_evidence_a_criterion_cannot_read_is_an_abort_and_not_a_crash(
    tmp_path, check_baseline, recorded
):
    evidence = recorded.passing()
    evidence["C1"] = {"reconcile": {}}
    doc, gaps = document(evidence)
    assert export.verdicts(doc)["C1"] == "abort"
    assert gaps[0].startswith("C1: evidence unreadable (KeyError")
    accepted(tmp_path, check_baseline, doc)


@pytest.mark.parametrize(("explained", "triage"), [(False, "defect"), (True, "explained")])
def test_a_failed_criterion_is_a_defect_unless_the_run_has_an_explanation(
    tmp_path, check_baseline, explained, triage, recorded
):
    evidence = recorded.passing() | {"C1": recorded("c01_fail")}
    doc, _ = document(evidence, explained=explained)
    assert doc["criteria"]["C1"]["verdict"] == "fail"
    assert doc["criteria"]["C1"]["triage"] == triage
    assert doc["criteria"]["C2"]["triage"] == "none"
    accepted(tmp_path, check_baseline, doc)


def test_the_bound_and_direction_of_each_criterion_are_the_contracts(tmp_path, recorded):
    doc, _ = document(recorded.passing())
    assert (doc["criteria"]["C5"]["direction"], doc["criteria"]["C5"]["bound"]) == ("max", 1.2)
    assert (doc["criteria"]["C12"]["direction"], doc["criteria"]["C12"]["bound"]) == ("min", 0.9)


def test_saved_evidence_recomputes_the_same_result_with_no_cluster(tmp_path, recorded):
    export.write_evidence(tmp_path, recorded.passing())
    assert export.FileSource(tmp_path).collect() == recorded.passing()
    assert export.FileSource(tmp_path / "nowhere").collect() == {}


def test_the_write_up_lists_every_criterion_and_the_timetable_entry(tmp_path, recorded):
    doc, _ = document(recorded.passing())
    entries = {"entries": [{"at_s": 900, "ends_at_s": 1000, "scenario": "node_loss", "seed": 3}]}
    text = export.render(doc, entries, ["a note"])
    assert all(f"| C{n} | pass |" in text for n in range(1, 16))
    assert "| 900 | 1000 | node_loss | 3 |" in text
    assert "- a note" in text
    assert "rehearsal: true" in text


def test_recompute_rewrites_a_run_folder_from_its_evidence(tmp_path, recorded):
    evidence = recorded.passing()
    del evidence["C9"]
    export.write_evidence(tmp_path, evidence)
    doc, _ = document(recorded.passing())
    (tmp_path / "soak-result.json").write_text(json.dumps(doc))
    (tmp_path / "timetable.json").write_text(json.dumps({"entries": []}))
    assert runner.recompute(tmp_path) == runner.ABORTED
    again = json.loads((tmp_path / "soak-result.json").read_text())
    assert export.verdicts(again)["C9"] == "abort"
    assert "| C9 | abort |" in (tmp_path / "soak-result.md").read_text()
