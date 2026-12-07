"""What the compile scenarios read from a job's events, on the rows of four real runs kept in
`fixtures/`, and what the two bundles they build hold, checked against the files they stand for.

The fixtures are the event rows and status of the jobs of a run of `just failures -k <id>` on
preset ci.
"""

import copy
import hashlib
import json
import tarfile
import tomllib
from io import BytesIO
from pathlib import Path

from dsy_acceptance.failures.artifacts import events as ev
from dsy_acceptance.failures.artifacts import heavy_compile
from dsy_eventstore import EventRow
from dsy_faults.bounds import REPO_ROOT

FIXTURES = Path(__file__).parent / "fixtures"
WHEELHOUSE = REPO_ROOT / "deploy/mirror/wheelhouse"


def load(name: str) -> list[EventRow]:
    document = json.loads((FIXTURES / f"{name}.json").read_text())
    return [EventRow.model_validate(r) for r in document["events"]]


def members(bundle: bytes) -> dict[str, bytes]:
    with tarfile.open(fileobj=BytesIO(bundle)) as tar:
        return {m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()}


def test_a_build_killed_for_memory_fails_twice_with_its_class_in_under_the_typing_bound():
    rows = load("compile_oom")
    attempts = ev.failed_attempts(rows, "b-build")
    assert [a.attempt for a in attempts] == [1, 2]
    assert all(a.reason.startswith("compile_oom: ") for a in attempts)
    seconds = [
        round((a.at - ev.started_at(rows, "b-build", a.attempt)).total_seconds(), 1)
        for a in attempts
    ]
    assert seconds == [8.9, 8.4]
    assert ev.failed_attempts(rows, "a-build") == []
    assert len(ev.finished(rows, "a-build")) == 1


def test_a_mirror_outage_fails_the_dependent_build_twice_while_the_cached_chain_is_skipped():
    rows = load("compile_mirror_down")
    attempts = ev.failed_attempts(rows, "b-build")
    assert [a.reason.split(":")[0] for a in attempts] == ["compile_dependency_unavailable"] * 2
    assert ev.backoffs_s(attempts) == [10.4]
    assert ev.cache_hits(rows, "a-build") == 1
    assert len(ev.finished(rows, "b-build")) == 1
    assert ev.job_reason(rows) is None


def test_a_damaged_component_is_found_by_the_simulate_and_rebuilt_once():
    rows = load("cached_wasm_corrupt")
    assert ev.cache_hits(rows, "build") == 1
    failed = ev.failed_attempts(rows)
    assert [(a.task, a.attempt) for a in failed] == [("sim", 1)]
    assert failed[0].reason.startswith("ARTIFACT_LOST: s3://dsy-components/")
    assert len(ev.finished(rows, "build")) == 1
    rebuilt = ev.finished(rows, "build")[-1] - failed[0].at
    assert round(rebuilt.total_seconds(), 1) == 9.7


def test_a_deleted_compile_worker_ends_its_attempt_by_heartbeat_and_the_build_runs_again():
    rows = load("compile_killed")
    failed = ev.failed_attempts(rows, "build")
    assert [(a.attempt, a.reason) for a in failed] == [
        (1, "heartbeat_timeout: activity Heartbeat timeout")
    ]
    assert ev.started_attempts(rows, "build") == 2
    assert len(ev.finished(rows, "build")) == 1
    assert ev.succeeded_twice(rows) == []


def test_a_build_that_completed_twice_is_found_by_the_count_of_its_executions():
    rows = load("compile_killed")
    done = next(r for r in rows if r.task_id == "build" and r.type.endswith("task.succeeded.v1"))
    again = copy.deepcopy(done)
    assert len(ev.finished([*rows, again], "build")) == 2
    assert ev.succeeded_twice([*rows, again]) == ["build"]


def test_a_skip_for_another_reason_is_not_counted_as_a_cache_hit():
    rows = load("cached_wasm_corrupt")
    skipped = next(r for r in rows if r.type.endswith("task.skipped.v1"))
    body = json.loads(skipped.body)
    body["data"]["reason"] = "other"
    changed = skipped.model_copy(update={"body": json.dumps(body)})
    assert ev.cache_hits([changed], "build") == 0


def test_the_mirror_bundle_locks_the_wheel_the_mirror_serves_by_its_hash_and_its_file_name():
    lock = tomllib.loads(members(heavy_compile.mirror_bundle("v"))["uv.lock"].decode())
    wheel = next(p for p in lock["package"] if p["name"] == "wdf-fixture")["wheels"][0]
    served = WHEELHOUSE / heavy_compile.WHEEL
    assert wheel["url"] == f"{heavy_compile.MIRROR}/{served.name}"
    assert wheel["hash"] == "sha256:" + hashlib.sha256(served.read_bytes()).hexdigest()
    assert served.name in (WHEELHOUSE / "index.html").read_text()


def test_the_memory_bundle_holds_a_module_that_touches_more_than_the_compile_slot_gives():
    files = members(heavy_compile.oom_bundle("v", 1536))
    source = files[f"{heavy_compile.OOM_MODULE}.py"].decode()
    assert "class Run(exports.Run)" in source
    assert f"bytearray({1536 * 1024 * 1024})" in source
    assert "dsy_workloads/__init__.py" in files


def test_two_variants_of_a_bundle_differ_in_bytes_so_neither_hits_the_cache_of_the_other():
    assert heavy_compile.mirror_bundle("one") != heavy_compile.mirror_bundle("two")
    assert heavy_compile.oom_bundle("one", 1536) != heavy_compile.oom_bundle("two", 1536)
