"""`control` against the fake: a batch call, a group, a job, a sample, and refusals."""

import hashlib
import json

import pytest
from dsy_loadgen.cli import main
from dsy_loadgen.control import ControlError, Controller, ledger_jobs, sample, selected
from dsy_loadgen.ledger import read
from dsy_loadgen.models import Selector


def control(api, run, *argv, endpoints=True):
    extra = ["--endpoint", api.dispatch_endpoint, "--control-endpoint", api.control_endpoint]
    return main(["control", run, *argv, *(extra if endpoints else [])])


def kinds(directory, *names):
    lines, _ = read(directory.ledger)
    return [line for line in lines if line.kind in names]


def statuses(api, tenant, key):
    return [job.status for job in api.jobs_of(tenant, key)]


def test_a_batch_cancel_writes_one_control_line_equal_to_the_fakes_summary(api, submit, capsys):
    directory = submit("r1", tenants=("acme", "acme"))
    twin_key = "s-r1-1"
    summary = Controller(api.control_url).batch("acme", twin_key, "cancel").counts

    assert control(api, "r1", "cancel", "--batch", "s-r1-0") == 0

    [line] = kinds(directory, "control")
    assert line.batch_key == "s-r1-0"
    assert line.counts.model_dump() == dict(summary)
    assert line.counts.applied == 3
    assert statuses(api, "acme", "s-r1-0") == ["cancelled"] * 3
    assert "applied=3" in capsys.readouterr().out


def test_a_control_line_is_followed_by_the_batch_counts(api, submit):
    directory = submit("r2")
    control(api, "r2", "cancel", "--batch", "s-r2-0")
    control_line, observation = kinds(directory, "control", "observation")
    assert observation.name == "batch"
    assert observation.batch_key == control_line.batch_key
    assert observation.value == {"cancelled": 3}


def test_a_group_sends_one_batch_call_and_one_line_for_each_call(api, submit):
    directory = submit("r3", tenants=("acme", "acme", "e2e"))
    before = api.calls["control-batch"]
    assert control(api, "r3", "cancel", "--group", "g") == 0
    assert api.calls["control-batch"] - before == 3
    lines = kinds(directory, "control")
    assert [line.batch_key for line in lines] == ["s-r3-0", "s-r3-1", "s-r3-2"]
    assert all(line.counts.applied == 3 for line in lines)


def test_a_refused_job_is_counted_with_its_code_and_the_rest_go_on(api, submit, capsys):
    directory = submit("r4")
    first, second, third = api.jobs_of("acme", "s-r4-0")
    api.set_status("acme", first.job_id, "succeeded")
    api.set_status("acme", second.job_id, "failed")

    assert control(api, "r4", "resume", "--batch", "s-r4-0") == 0

    [line] = kinds(directory, "control")
    assert line.counts.model_dump() == {"applied": 0, "requested": 0, "noop": 0, "refused": 3}
    out = capsys.readouterr().out
    assert "refused ALREADY_ENDED: 2" in out
    assert "refused NOT_PAUSED: 1" in out
    notes = [n.text for n in kinds(directory, "note")]
    assert "control resume: 2 refused ALREADY_ENDED" in notes


def test_a_job_control_names_its_job_and_counts_the_outcome(api, submit):
    directory = submit("r5")
    job = api.jobs_of("acme", "s-r5-0")[1]
    assert control(api, "r5", "pause", "--job", job.job_id) == 0
    [line] = kinds(directory, "control")
    assert line.job_id == job.job_id
    assert line.counts.applied == 1
    assert statuses(api, "acme", "s-r5-0") == ["accepted", "paused", "accepted"]


def test_a_sample_is_the_same_for_the_same_seed(api, submit):
    directory = submit("r6", per_call=10)
    lines, _ = read(directory.ledger)
    jobs = ledger_jobs(lines)
    assert sample(jobs, 0.3, 5) == sample(jobs, 0.3, 5)
    assert len(sample(jobs, 0.3, 5)) == 3
    assert sample(jobs, 0.3, 5) != sample(jobs, 0.3, 6)

    assert control(api, "r6", "cancel", "--sample", "0.3", "--seed", "5") == 0
    [line] = kinds(directory, "control")
    assert set(line.job_ids) == {job.job_id for job in sample(jobs, 0.3, 5)}
    assert statuses(api, "acme", "s-r6-0").count("cancelled") == 3


def test_a_sample_over_one_is_a_usage_error(api, submit, capsys):
    submit("r7")
    assert control(api, "r7", "cancel", "--sample", "2", "--seed", "1") == 2
    assert control(api, "r7", "cancel", "--sample", "0.5") == 2
    assert "--seed" in capsys.readouterr().err


def test_an_unknown_target_is_a_usage_error(api, submit):
    submit("r8")
    assert control(api, "r8", "cancel", "--batch", "nosuch") == 2
    assert control(api, "r8", "cancel", "--group", "nosuch") == 2
    assert control(api, "r8", "cancel", "--job", "00000000-0000-0000-0000-000000000000") == 2


def test_a_missing_run_is_a_usage_error(api):
    assert control(api, "none", "cancel", "--batch", "k") == 2


def test_an_api_that_is_not_ready_is_refused(api, submit):
    submit("r9")
    api.ready = False
    assert control(api, "r9", "cancel", "--batch", "s-r9-0") == 4


def test_an_unknown_batch_on_the_api_ends_the_command_with_1(api, submit):
    directory = submit("r10")
    with pytest.raises(ControlError):
        Controller(api.control_url).batch("acme", "nosuch", "cancel")
    api.fail("control-batch", "BATCH_NOT_FOUND")
    assert control(api, "r10", "cancel", "--batch", "s-r10-0") == 1
    assert not kinds(directory, "control")


@pytest.mark.parametrize(
    "selector, numbers, hits",
    [
        (Selector(), [0, 5, 99], [0, 5, 99]),
        (Selector(start=2, stop=5), [1, 2, 4, 5], [2, 4]),
        (Selector(start=1, every=3), [0, 1, 2, 4, 7, 8], [1, 4, 7]),
        (Selector(start=0, stop=10, every=2), [0, 1, 2, 9, 10], [0, 2]),
    ],
)
def test_a_selector_is_a_range_or_every_kth_job(selector, numbers, hits):
    assert [n for n in numbers if selected(selector, n)] == hits


def test_two_every_selectors_with_other_offsets_are_disjoint():
    odd, even = Selector(start=1, every=2), Selector(start=0, every=2)
    assert not any(selected(odd, n) and selected(even, n) for n in range(50))


def test_the_scenario_fixture_is_valid(scenario):
    from dsy_loadgen.scenario import parse

    parsed, found = parse(scenario())
    assert parsed and not found


def test_a_group_goes_on_past_a_batch_the_api_does_not_hold(api, submit, capsys):
    directory = submit("r11", tenants=("acme", "acme", "acme"))
    api.fail("control-batch", "BATCH_NOT_FOUND")
    assert control(api, "r11", "cancel", "--group", "g") == 0
    assert [line.batch_key for line in kinds(directory, "control")] == ["s-r11-1", "s-r11-2"]
    assert "skipped s-r11-0" in capsys.readouterr().err
    assert statuses(api, "acme", "s-r11-1") == ["cancelled"] * 3


PATCH = {"schema": "urn:dsy:schema:job:1.0", "tasks": {"patched": True}}
FORMAT_REFUSAL = "CHECKPOINT_FORMAT_UNREADABLE"


def patch_file(tmp_path, template=PATCH):
    path = tmp_path / "patch.json"
    path.write_text(json.dumps(template))
    return str(path)


def paused_job(api, key, refuses=None):
    job = api.jobs_of("acme", key)[0]
    api.give_workflow("acme", job.job_id, refuses_patch=refuses)
    api.set_status("acme", job.job_id, "paused")
    return job


def test_a_patched_resume_sends_the_template_and_records_its_sha256(api, submit, tmp_path, capsys):
    directory = submit("p1")
    job = paused_job(api, "s-p1-0")

    assert control(api, "p1", "resume", "--job", job.job_id, "--patch", patch_file(tmp_path)) == 0

    assert api.patches_of("acme", job.job_id) == [PATCH]
    [line] = kinds(directory, "control")
    assert line.job_id == job.job_id
    assert line.counts.model_dump() == {"applied": 0, "requested": 1, "noop": 0, "refused": 0}
    [note] = [n.text for n in kinds(directory, "note") if "patch" in n.text]
    canonical = json.dumps(PATCH, sort_keys=True, separators=(",", ":")).encode()
    assert (
        note == f"control resume: patch patch.json sha256 {hashlib.sha256(canonical).hexdigest()}"
    )
    assert statuses(api, "acme", "s-p1-0")[0] == "accepted"
    assert "requested=1" in capsys.readouterr().out


def test_a_refused_patch_is_the_outcome_of_the_control_line_and_the_command_exits_0(
    api, submit, tmp_path, capsys
):
    directory = submit("p2")
    job = paused_job(api, "s-p2-0", refuses=FORMAT_REFUSAL)

    assert control(api, "p2", "resume", "--job", job.job_id, "--patch", patch_file(tmp_path)) == 0

    [line] = kinds(directory, "control")
    assert line.counts.model_dump() == {"applied": 0, "requested": 0, "noop": 0, "refused": 1}
    notes = [n.text for n in kinds(directory, "note")]
    assert f"control resume: 1 refused {FORMAT_REFUSAL}" in notes
    assert statuses(api, "acme", "s-p2-0")[0] == "paused"
    assert f"refused {FORMAT_REFUSAL}: 1" in capsys.readouterr().out


def test_a_batch_target_patches_each_of_its_jobs(api, submit, tmp_path):
    directory = submit("p3", per_call=2)
    jobs = api.jobs_of("acme", "s-p3-0")
    for job in jobs:
        api.give_workflow("acme", job.job_id)
        api.set_status("acme", job.job_id, "paused")

    assert control(api, "p3", "resume", "--batch", "s-p3-0", "--patch", patch_file(tmp_path)) == 0

    assert [len(api.patches_of("acme", job.job_id)) for job in jobs] == [1, 1]
    [line] = kinds(directory, "control")
    assert line.counts.requested == 2


def test_a_patch_of_a_job_that_never_started_is_refused_with_its_code(api, submit, tmp_path):
    directory = submit("p4")
    job = api.jobs_of("acme", "s-p4-0")[0]
    api.set_status("acme", job.job_id, "paused")

    assert control(api, "p4", "resume", "--job", job.job_id, "--patch", patch_file(tmp_path)) == 0

    [line] = kinds(directory, "control")
    assert line.counts.refused == 1
    assert "control resume: 1 refused PATCH_NOT_STARTED" in [
        n.text for n in kinds(directory, "note")
    ]


def test_a_patch_is_a_usage_error_unless_it_is_a_resume_of_a_json_object(api, submit, tmp_path):
    submit("p5")
    good = patch_file(tmp_path)
    assert control(api, "p5", "pause", "--batch", "s-p5-0", "--patch", good) == 2
    assert control(api, "p5", "resume", "--batch", "s-p5-0", "--patch", str(tmp_path / "no")) == 2
    assert (
        control(api, "p5", "resume", "--batch", "s-p5-0", "--patch", patch_file(tmp_path, [])) == 2
    )
