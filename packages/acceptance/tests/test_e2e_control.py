"""Scenario C1 against a fake job: each verdict without a cluster."""

import hashlib
import io
import json
import tarfile
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from dsy_acceptance.clients import Failed
from dsy_acceptance.e2e import control
from dsy_kernel import paced
from dsy_workloads import paced_sim


class FakeJob:
    """Walks a script of status answers, one per read, and holds the last forever. Actions are
    recorded and may change the script."""

    def __init__(self, *script: dict):
        self.script, self.calls = list(script), []

    def submit_one(self, document: dict, batch_key: str) -> str:
        return "job-1"

    def status(self, job_id: str) -> dict:
        return self.script.pop(0) if len(self.script) > 1 else self.script[0]

    def act(self, job_id: str, action: str) -> dict:
        self.calls.append(action)
        return {
            "status": "running",
            "view": {"pause": "pausing", "resume": "resume-pending"}[action],
        }


def at(status: str, view: str | None = None, **tasks: str) -> dict:
    listed = [{"id": name, "state": state} for name, state in tasks.items()]
    return {"status": status, "view": view, "detail": {"tasks": listed}}


RUNNING = at("running", sim="running")
PAUSED = at("paused", sim="paused")
DONE = at("succeeded", sim="succeeded")
FAST = (1.0, 0.3, 1.0)


def run(fake: FakeJob, timeouts=FAST):
    return control.pause_resume(fake, fake.act, {}, "e2e-1", timeouts)


def test_a_paused_and_resumed_job_passes():
    fake = FakeJob(RUNNING, at("running", "pausing", sim="running"), PAUSED, DONE)
    trail = run(fake)
    assert fake.calls == ["pause", "resume"]
    assert trail.states == ["running", "pausing", "paused", "resume-pending", "succeeded"]


def test_a_job_that_never_pauses_names_its_last_state():
    fake = FakeJob(RUNNING, at("running", "pausing", sim="running"))
    with pytest.raises(AssertionError, match=r"no pause of job-1 .*last pausing"):
        run(fake)


def test_a_slot_that_is_not_released_fails():
    fake = FakeJob(RUNNING, at("paused", sim="running"))
    with pytest.raises(AssertionError, match=r"paused but tasks \['sim'\] still hold a slot"):
        run(fake)


def test_a_resume_that_does_not_finish_names_its_last_state():
    fake = FakeJob(RUNNING, PAUSED, at("running", "resume-pending", sim="ready"))
    with pytest.raises(AssertionError, match=r"no success of job-1 .*last resume-pending"):
        run(fake)


def test_a_job_that_ends_before_the_pause_fails():
    fake = FakeJob(RUNNING, DONE)
    with pytest.raises(AssertionError, match=r"ended succeeded before pause"):
        run(fake)


# C.3 of epic 18: a paused paced job ends from its checkpoint, with a patched bundle too. The fake
# store holds what the real guest writes: paced_sim run over PACED, whose results.xml and
# checkpoint data are the bytes the cluster's store would hold.

JOB = "5b2c1f4e-0000-4000-8000-000000000001"
TOTAL = control.PACED["args"]["sim_seconds"]
PAUSED_AT = 120


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def reference(uri: str, data: bytes, attempt: str) -> dict:
    return {
        "uri": uri,
        "sha256": sha(data),
        "size": len(data),
        "name": uri.rpartition("/")[2],
        "kind": "result" if "dsy-results" in uri else "checkpoint",
        "producer": {"job": JOB, "task": "sim", "attempt": attempt},
    }


KEY = f"e2e/batch/{JOB}/7/sim"


class Store:
    """The objects of a fake store by uri, with the checkpoints a guest stored."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put(self, reference: dict, data: bytes) -> dict:
        self.objects[reference["uri"]] = data
        return reference

    def checkpoint(
        self, second: int, attempt: str, progress: float | None = None, segment: int = 1
    ) -> dict:
        data = paced_sim.encode(second, paced.advance(paced.start(7), 0, second, 2))
        base = f"s3://dsy-checkpoints/{KEY}/{attempt}/{segment}"
        stored = self.put(reference(f"{base}/data.bin", data, attempt), data)
        meta = {
            "format_version": 1,
            "objects": [stored],
            "progress": second / TOTAL if progress is None else progress,
            "wasm_sha256": "0" * 64,
        }
        body = json.dumps(meta, sort_keys=True).encode()
        return self.put(reference(f"{base}/checkpoint.json", body, attempt), body)

    def result(self, attempt: str, seed: int = 7) -> dict:
        with tempfile.TemporaryDirectory() as out:
            paced_sim.paced_sim(
                seed, control.PACED["args"], Path(out), sleep=lambda s: None, clock=lambda: 0.0
            )
            data = (Path(out) / "results.xml").read_bytes()
        uri = f"s3://dsy-results/{KEY}/{attempt}/results.xml"
        return self.put(reference(uri, data, attempt), data)


class Reads:
    def __init__(
        self,
        store: Store,
        inputs: list[dict],
        events: list | None = None,
        beat: dict | None = None,
    ):
        self.store, self.inputs, self._events, self._beat = store, inputs, events or [], beat

    def beat(self, job_id: str) -> dict | None:
        return self._beat

    def fetch(self, uri: str, role: str) -> bytes:
        return self.store.objects[uri]

    def requests(self, job_id: str) -> list[dict]:
        return self.inputs

    def events(self, job_id: str) -> list:
        return self._events


def scheduled(attempt: int, resume_counter: int, restore: dict | None) -> dict:
    data = {"resume_checkpoint": restore} if restore else {}
    return {
        "request": {"taskid": "sim", "data": data},
        "task_attempt": attempt,
        "resume_counter": resume_counter,
    }


def resumed_run(store: Store) -> tuple[control.Trail, Reads, control.Checkpoint]:
    """A job paused at PAUSED_AT whose attempt r1a1 restored the row and stored one more."""
    row = store.checkpoint(PAUSED_AT, "r0a1", segment=2)
    store.checkpoint(PAUSED_AT + 100, "r1a1")
    trail = control.Trail()
    trail.job_id = JOB
    trail.paused = at("paused", sim="paused")
    trail.paused["detail"]["tasks"][0]["checkpoint"] = row
    trail.ended = {**DONE, "results": [store.result("r1a1")]}
    reads = Reads(store, [scheduled(1, 0, None), scheduled(1, 1, row)])
    return trail, reads, control.stored_before_pause(trail, reads, TOTAL)


def test_a_checkpoint_row_is_read_with_its_progress_and_second():
    store = Store()
    row = store.checkpoint(PAUSED_AT, "r0a1")
    kept = control.read_checkpoint(lambda uri: store.objects[uri], row, TOTAL)
    assert (kept.second, kept.progress) == (PAUSED_AT, PAUSED_AT / TOTAL)


def test_a_checkpoint_whose_progress_disagrees_with_its_data_fails():
    store = Store()
    row = store.checkpoint(PAUSED_AT, "r0a1", progress=0.9)
    with pytest.raises(Failed, match=r"progress 0.9 but its data is at second 120 of 350"):
        control.read_checkpoint(lambda uri: store.objects[uri], row, TOTAL)


def test_an_object_that_does_not_hash_to_its_reference_fails():
    store = Store()
    row = store.checkpoint(PAUSED_AT, "r0a1")
    store.objects[row["uri"]] = b"{}"
    with pytest.raises(Failed, match="does not hash to"):
        control.read_checkpoint(lambda uri: store.objects[uri], row, TOTAL)


def test_a_paused_job_with_no_checkpoint_row_fails():
    trail = control.Trail()
    trail.job_id = JOB
    trail.paused = at("paused", sim="paused")
    with pytest.raises(Failed, match="paused with no checkpoint row"):
        control.stored_before_pause(trail, Reads(Store(), [], []), TOTAL)


def test_a_resume_from_the_stored_checkpoint_passes():
    trail, reads, kept = resumed_run(Store())
    resumed = control.check_restore(trail, reads, kept, TOTAL)
    assert control.attempt_of(resumed) == "r1a1"


def test_a_resumed_attempt_that_restores_another_checkpoint_fails():
    store = Store()
    trail, reads, kept = resumed_run(store)
    reads.inputs[-1] = scheduled(1, 1, store.checkpoint(60, "r0a1"))
    with pytest.raises(Failed, match="restores .* not the paused row"):
        control.check_restore(trail, reads, kept, TOTAL)


def test_a_resumed_attempt_that_starts_over_fails():
    trail, reads, kept = resumed_run(Store())
    reads.inputs[-1] = scheduled(1, 1, None)
    with pytest.raises(Failed, match="restores None"):
        control.check_restore(trail, reads, kept, TOTAL)


def test_a_resumed_attempt_that_stored_no_checkpoint_fails():
    store = Store()
    trail, reads, kept = resumed_run(store)
    del store.objects[f"s3://dsy-checkpoints/{KEY}/r1a1/1/checkpoint.json"]
    with pytest.raises(Failed, match="stored no checkpoint at .*/r1a1/1/checkpoint.json"):
        control.check_restore(trail, reads, kept, TOTAL)


def test_a_resumed_attempt_that_stores_no_progress_past_its_start_fails():
    store = Store()
    trail, reads, kept = resumed_run(store)
    store.checkpoint(PAUSED_AT, "r1a1")
    with pytest.raises(Failed, match="not past its start"):
        control.check_restore(trail, reads, kept, TOTAL)


def test_a_result_of_another_seed_fails():
    store = Store()
    trail, reads, kept = resumed_run(store)
    trail.ended["results"] = [store.result("r1a1", seed=8)]
    with pytest.raises(Failed, match="differs from the straight run"):
        control.check_restore(trail, reads, kept, TOTAL)


def test_a_result_of_the_first_attempt_fails():
    store = Store()
    trail, reads, kept = resumed_run(store)
    trail.ended["results"] = [store.result("r0a1")]
    with pytest.raises(Failed, match="not from the resumed attempt r1a1"):
        control.check_restore(trail, reads, kept, TOTAL)


def test_a_patched_bundle_is_another_source_with_the_same_checkpoint_format():
    plain, patched = control.paced_bundle("c1"), control.paced_bundle("c1", "run-1")
    read = {}
    for name, data in (("plain", plain), ("patched", patched)):
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            read[name] = {m.name: tar.extractfile(m).read() for m in tar.getmembers()}
    assert sha(plain) != sha(patched)
    assert read["plain"]["checkpoint-formats.json"] == read["patched"]["checkpoint-formats.json"]
    assert json.loads(read["plain"]["checkpoint-formats.json"]) == {"reads": [1], "writes": [1]}
    changed = [n for n in read["plain"] if read["plain"][n] != read["patched"][n]]
    assert changed == ["dsy_workloads/paced_sim.py"]


def test_a_patched_resume_carries_the_template_to_the_resume_call(monkeypatch):
    sent = []

    def request(url, method, body, timeout_s):
        sent.append((url, json.loads(body)))
        return 200, {"status": "running", "view": "resume-pending"}

    monkeypatch.setattr(control.api, "request", request)
    client = control.api.Api("http://d", "http://c", "e2e")
    act = control.control_call(client)
    act("job-1", "pause")
    act("job-1", "resume", {"tasks": {}})
    assert [body for _, body in sent] == [
        {"reason": "e2e"},
        {"reason": "e2e", "template": {"tasks": {}}},
    ]


def test_pause_resume_hands_the_patch_to_the_resume_only():
    fake = FakeJob(RUNNING, PAUSED, DONE)
    seen = []

    def act(job_id, action, template=None):
        seen.append((action, template))
        return fake.act(job_id, action)

    control.pause_resume(fake, act, {}, "e2e-1", FAST, patch={"tasks": {}})
    assert seen == [("pause", None), ("resume", {"tasks": {}})]


def build_events(*names: str) -> list:
    """Events named `task:event`, or `event` for one of the job."""
    return [
        SimpleNamespace(type=f"dev.dsy.{name}.v1", task_id=task or None, body="{}")
        for task, _, name in (n.rpartition(":") for n in names)
    ]


def component(sha_char: str) -> dict:
    return {"kind": "component", "sha256": sha_char * 64, "uri": f"s3://dsy-components/{sha_char}"}


def recompiled_run(events: list, first: str = "a", now: str = "b") -> tuple[control.Trail, Reads]:
    trail = control.Trail()
    trail.job_id = JOB
    inputs = [scheduled(1, 0, None), scheduled(1, 1, None)]
    for task_input, sha_char in zip(inputs, (first, now), strict=True):
        task_input["request"]["data"]["inputs"] = [component(sha_char)]
    return trail, Reads(Store(), inputs, events)


RAN_AGAIN = ("sim:task.started", "job.resumed", "build:task.started", "build:task.succeeded")


def test_a_resume_after_which_the_compile_ran_and_the_component_changed_passes():
    control.check_recompiled(*recompiled_run(build_events("build:task.skipped", *RAN_AGAIN)))


def test_a_compile_that_was_a_cache_hit_after_the_resume_fails():
    events = build_events("build:task.started", "job.resumed", "build:task.skipped")
    with pytest.raises(Failed, match="want a compile that ran, no hit"):
        control.check_recompiled(*recompiled_run(events))


def test_a_resumed_attempt_that_reads_the_old_component_fails():
    with pytest.raises(Failed, match="reads the component of the first attempt"):
        control.check_recompiled(*recompiled_run(build_events(*RAN_AGAIN), "a", "a"))


def test_the_guest_counts_as_running_only_once_a_heartbeat_names_a_checkpoint():
    def running(beat: dict | None) -> bool:
        return control.guest_checkpointed(Reads(Store(), [], beat=beat))(JOB)

    assert not running(None)
    # A worker staging or warming the component beats with no progress and no checkpoint.
    assert not running({"progress": None, "checkpoint": None})
    assert not running({"progress": 0.1, "checkpoint": None})
    assert running({"progress": 0.1, "checkpoint": {"uri": "s3://dsy-checkpoints/x"}})
