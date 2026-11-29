"""The aggregate index builder and reader, without a store."""

import hashlib
import io
import tracemalloc
from pathlib import Path

import pytest
from dsy_artifactclient.aggregate import build_index, open_results, put_index, read_index
from dsy_artifactclient.contract import Refused, check_index
from dsy_artifactclient.errors import ArtifactLost, ArtifactNotFound
from dsy_artifactclient.models import IndexEntry
from dsy_events.models import AttemptReference, ContentReference, ProducerRef
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

JOB = "123e4567-e89b-42d3-a456-426614174000"
TENANT = "acme"
HEADER = {"job": JOB, "tenant": TENANT, "task": "aggregate-0", "partial": "refuse"}
TASK_IDS = st.from_regex(r"[a-z0-9][a-z0-9._-]{0,20}", fullmatch=True)


def result(task: str, tenant: str = TENANT) -> AttemptReference:
    digest = hashlib.sha256(task.encode()).hexdigest()
    return AttemptReference(
        uri=f"s3://dsy-results/{tenant}/b1/{JOB}/1/{task}/r0a1/result.xml",
        sha256=digest,
        size=1024,
        name="result.xml",
        kind="result",
        producer=ProducerRef(job=JOB, task=task, attempt="r0a1"),
    )


def entry(task: str, status: str = "succeeded", tenant: str = TENANT) -> IndexEntry:
    reference = result(task, tenant) if status == "succeeded" else None
    return IndexEntry(task=task, status=status, reference=reference)


def built(entries, **header) -> bytes:
    out = io.BytesIO()
    build_index(entries, {**HEADER, **header}, out)
    return out.getvalue()


class IndexClient:
    """Serves one index object and has no other call, so a reader that lists cannot run."""

    def __init__(self, data: bytes):
        self.data = data

    def get(self, reference, dest: Path, **_):
        dest.write_bytes(self.data)


def index_reference(data: bytes) -> ContentReference:
    digest = hashlib.sha256(data).hexdigest()
    return ContentReference(
        uri=f"s3://dsy-sources/sha256/{digest[:2]}/{digest}",
        sha256=digest,
        size=len(data),
        name="index.jsonl",
        kind="index",
    )


def read(data: bytes, tenant: str = TENANT) -> list[IndexEntry]:
    return list(read_index(IndexClient(data), index_reference(data), tenant))


@given(st.lists(TASK_IDS, unique=True, max_size=20).flatmap(st.permutations))
def test_index_bytes_are_the_same_for_equal_sets_in_order(tasks):
    first = built(entry(t) for t in sorted(tasks))
    second = built(entry(t).model_dump() for t in sorted(tasks))
    assert first == second
    assert hashlib.sha256(first).hexdigest() == hashlib.sha256(second).hexdigest()
    check_index(first.decode())
    assert [e.task for e in read(first)] == sorted(tasks)


def test_the_built_object_is_canonical_json_lines():
    data = built([entry("a"), entry("b", "failed")])
    lines = data.decode().split("\n")
    assert lines[0].startswith('{"job":')
    assert lines[2] == '{"status":"failed","task":"b"}'
    assert lines[-1] == ""


@pytest.mark.parametrize(
    "tasks", [["b", "a"], ["a", "a"], ["a", "c", "b"]], ids=["descending", "repeated", "late"]
)
def test_out_of_order_or_repeated_entries_are_refused(tasks):
    with pytest.raises(Refused, match="^out-of-order: "):
        built(entry(t) for t in tasks)


def test_an_entry_that_breaks_the_format_is_refused_by_the_builder():
    with pytest.raises(Refused, match="^entry-without-reference: "):
        built([IndexEntry(task="a", status="succeeded")])
    with pytest.raises(Refused, match="^reference-with-failure-status: "):
        built([IndexEntry(task="a", status="failed", reference=result("a"))])
    summary = result("a").model_copy(update={"kind": "summary"})
    with pytest.raises(Refused, match="^wrong-kind: "):
        built([IndexEntry(task="a", status="succeeded", reference=summary)])


def test_partial_policy_refuse_and_allow():
    entries = [entry("a"), entry("b", "failed"), entry("c", "missing")]
    with pytest.raises(Refused, match="^partial-refused: b is failed"):
        read(built(entries, partial="refuse"))
    assert [e.status for e in read(built(entries, partial="allow"))] == [
        "succeeded",
        "failed",
        "missing",
    ]


def test_foreign_tenant_result_is_refused():
    other = [entry("a"), entry("b", tenant="rival")]
    with pytest.raises(Refused, match="^foreign-tenant: b reads s3://dsy-results/rival/"):
        read(built(other, partial="allow"))
    with pytest.raises(Refused, match="^foreign-tenant: the index is of acme, not rival"):
        read(built([entry("a")]), tenant="rival")


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"", "header-not-first"),
        (built([entry("a")]).split(b"\n", 1)[1], "header-not-first"),
        (built([]) + built([]), "header-not-first"),
        (built([entry("a")]) + b"not json\n", "schema-violation"),
        (built([entry("a")]) + b'{"status":"seen","task":"b"}\n', "schema-violation"),
        (built([entry("b")]) + built([entry("a")]).split(b"\n", 1)[1], "out-of-order"),
    ],
)
def test_a_reader_refuses_what_the_loader_refuses(data, reason):
    with pytest.raises(Refused, match=f"^{reason}: "):
        read(data)


def test_a_reader_refuses_an_object_that_is_not_an_index():
    summary = index_reference(b"x").model_copy(update={"kind": "manifest"})
    with pytest.raises(Refused, match="^wrong-kind: "):
        list(read_index(IndexClient(b""), summary, TENANT))


class Sink:
    """A binary stream that keeps only the hash and the size of what it was given."""

    def __init__(self):
        self.digest, self.size = hashlib.sha256(), 0

    def write(self, data: bytes) -> None:
        self.digest.update(data)
        self.size += len(data)


MEMORY_BOUND = 4 * 1024 * 1024


def peak_of(run) -> int:
    tracemalloc.start()
    try:
        run()
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def test_hundred_thousand_entries_build_in_bounded_memory(tmp_path):
    count, sink = 100_000, Sink()
    peak = peak_of(lambda: build_index((entry(f"t{i:06d}") for i in range(count)), HEADER, sink))
    assert sink.size > 8 * MEMORY_BOUND
    assert peak < MEMORY_BOUND

    path = tmp_path / "index.jsonl"
    with path.open("wb") as out:
        build_index((entry(f"t{i:06d}") for i in range(count)), HEADER, out)
    reference = index_reference(b"")
    reference = reference.model_copy(update={"size": path.stat().st_size})

    class FileClient:
        def get(self, reference, dest: Path, **_):
            dest.symlink_to(path)

    seen = 0

    def drain():
        nonlocal seen
        for _ in read_index(FileClient(), reference, TENANT):
            seen += 1

    assert peak_of(drain) < MEMORY_BOUND
    assert seen == count


class UploadClient:
    """Keeps what the builder wrote to the scratch file, which is gone once `put_index` returns."""

    def __init__(self):
        self.calls = []

    def put_content(self, path: Path, kind, name, **options):
        self.calls.append((path.name, path.read_bytes(), kind, name, options))
        return "uploaded"


def test_put_index_uploads_the_built_object_as_an_index():
    client, progress = UploadClient(), object()
    reference = put_index(client, [entry("a")], HEADER, deadline=12.5, progress=progress)
    assert reference == "uploaded"
    assert client.calls == [
        (
            "index.jsonl",
            built([entry("a")]),
            "index",
            "index.jsonl",
            {"deadline": 12.5, "progress": progress},
        )
    ]


def test_put_index_passes_no_deadline_and_no_progress_by_default():
    client = UploadClient()
    put_index(client, [], HEADER)
    assert client.calls[0][4] == {"deadline": None, "progress": None}


def test_put_index_refuses_an_entry_out_of_order_before_uploading():
    client = UploadClient()
    with pytest.raises(Refused, match="^out-of-order: "):
        put_index(client, [entry("b"), entry("a")], HEADER)
    assert client.calls == []


class ResultClient:
    """Writes each result to its path and records the call and whether the previous file is gone."""

    def __init__(self, lost: set[str] = frozenset()):
        self.lost = lost
        self.calls = []
        self.paths = []

    def get(self, reference, dest: Path, **options):
        self.calls.append((reference.producer.task, dest, options))
        self.paths.append(dest)
        if reference.producer.task in self.lost:
            raise ArtifactLost("gone", ArtifactNotFound("first cause"))
        dest.write_bytes(reference.producer.task.encode())


def test_open_results_yields_each_entry_with_its_verified_file(tmp_path):
    client, seen, progress = ResultClient(), [], object()
    for item, path in open_results(
        client, [entry("a"), entry("b")], tmp_path, deadline=3.0, progress=progress
    ):
        seen.append((item.task, path, path.read_bytes()))
    assert seen == [
        ("a", tmp_path / "a.result.xml", b"a"),
        ("b", tmp_path / "b.result.xml", b"b"),
    ]
    assert [options for *_, options in client.calls] == [
        {"deadline": 3.0, "progress": progress}
    ] * 2


def test_open_results_passes_no_deadline_and_no_progress_by_default(tmp_path):
    client = ResultClient()
    list(open_results(client, [entry("a")], tmp_path))
    assert client.calls[0][2] == {"deadline": None, "progress": None}


def test_open_results_keeps_one_file_at_a_time(tmp_path):
    client = ResultClient()
    on_disk = []
    for _ in open_results(client, [entry("a"), entry("b"), entry("c")], tmp_path):
        on_disk.append(sorted(p.name for p in tmp_path.iterdir()))
    assert on_disk == [["a.result.xml"], ["b.result.xml"], ["c.result.xml"]]
    assert list(tmp_path.iterdir()) == []


def test_open_results_yields_an_entry_that_did_not_succeed_with_no_file(tmp_path):
    client = ResultClient()
    items = []
    for item, path in open_results(
        client, [entry("a"), entry("b", "failed"), entry("c")], tmp_path
    ):
        items.append((item.task, path, sorted(p.name for p in tmp_path.iterdir())))
    assert items == [
        ("a", tmp_path / "a.result.xml", ["a.result.xml"]),
        ("b", None, []),
        ("c", tmp_path / "c.result.xml", ["c.result.xml"]),
    ]
    assert [task for task, *_ in client.calls] == ["a", "c"]


def test_open_results_names_the_task_of_a_lost_result_and_keeps_the_cause(tmp_path):
    client = ResultClient(lost={"b"})
    seen = []
    with pytest.raises(ArtifactLost, match="^result of task b: gone$") as raised:
        for item, _ in open_results(client, [entry("a"), entry("b")], tmp_path):
            seen.append(item.task)
    assert seen == ["a"]
    assert raised.value.code == "ARTIFACT_LOST"
    assert str(raised.value.cause) == "first cause"
    assert isinstance(raised.value.__cause__, ArtifactLost)
    assert list(tmp_path.iterdir()) == []


def test_open_results_removes_the_file_when_the_consumer_stops(tmp_path):
    results = open_results(ResultClient(), [entry("a"), entry("b")], tmp_path)
    _, path = next(results)
    assert path.exists()
    results.close()
    assert not path.exists()


def test_open_results_ignores_a_file_that_cannot_be_removed_on_exit(tmp_path, monkeypatch):
    results = open_results(ResultClient(), [entry("a")], tmp_path)
    _, path = next(results)

    def refuse(self, missing_ok=False):
        raise PermissionError("busy")

    monkeypatch.setattr(Path, "unlink", refuse)
    results.close()
    assert path.exists()


@pytest.mark.parametrize(
    ("build", "message"),
    [
        (
            lambda: [IndexEntry(task="a", status="succeeded")],
            "entry-without-reference: a succeeded and has no reference",
        ),
        (
            lambda: [IndexEntry(task="a", status="failed", reference=result("a"))],
            "reference-with-failure-status: a is failed and has a reference",
        ),
        (
            lambda: [
                IndexEntry(
                    task="a",
                    status="succeeded",
                    reference=result("a").model_copy(update={"kind": "summary"}),
                )
            ],
            "wrong-kind: a references a summary, not a result",
        ),
        (lambda: [entry("b"), entry("a")], "out-of-order: a follows b"),
    ],
    ids=["no-reference", "failed-with-reference", "wrong-kind", "out-of-order"],
)
def test_the_builder_says_which_task_breaks_which_rule(build, message):
    with pytest.raises(Refused) as raised:
        built(build())
    assert str(raised.value) == message


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "header-not-first: the object has no header"),
        (
            built([entry("a")]).split(b"\n", 1)[1],
            "header-not-first: line 1 is an entry",
        ),
        (built([]) + built([]), "header-not-first: line 2 is a header"),
        (
            built([entry("a")]) + b"not json\n",
            "schema-violation: line 3 is not JSON: Expecting value: line 1 column 1 (char 0)",
        ),
        (b"[1]\n", "header-not-first: line 1 is an entry"),
        (
            built([entry("a")]) + b'{"status":"seen","task":"b"}\n',
            None,
        ),
    ],
    ids=["empty", "entry-first", "second-header", "not-json", "array-first", "bad-entry"],
)
def test_the_reader_says_which_line_breaks_which_rule(data, message):
    with pytest.raises(Refused) as raised:
        read(data)
    if message is not None:
        assert str(raised.value) == message
    else:
        assert str(raised.value).startswith("schema-violation: line 3: ")
        assert "\n" not in str(raised.value)
        assert "  " not in str(raised.value)


def test_a_header_that_breaks_the_schema_is_refused_with_its_line_number():
    bad = b'{"schema":"dsy.artifact.index/1"}\n'
    with pytest.raises(Refused, match="^schema-violation: line 1: "):
        read(bad)


def test_the_reader_names_the_kind_and_uri_of_an_object_that_is_not_an_index():
    reference = index_reference(b"x").model_copy(update={"kind": "manifest"})
    with pytest.raises(Refused) as raised:
        list(read_index(IndexClient(b""), reference, TENANT))
    assert str(raised.value) == f"wrong-kind: {reference.uri} is a manifest, not an index"


def test_the_reader_names_the_task_and_status_that_the_index_refuses():
    data = built([entry("a"), entry("b", "missing")], partial="refuse")
    with pytest.raises(Refused) as raised:
        read(data)
    assert str(raised.value) == "partial-refused: b is missing and the index refuses"


def test_the_reader_yields_entries_in_order_and_lets_a_refusal_come_after_the_good_ones():
    data = built([entry("a"), entry("b"), entry("c", tenant="rival")], partial="allow")
    seen = []
    with pytest.raises(Refused, match="^foreign-tenant: c reads s3://dsy-results/rival/"):
        for item in read_index(IndexClient(data), index_reference(data), TENANT):
            seen.append(item.task)
    assert seen == ["a", "b"]


def test_a_result_under_a_prefix_that_only_starts_like_the_tenant_is_foreign():
    data = built([entry("a", tenant="acmeX")], partial="allow")
    with pytest.raises(Refused, match="^foreign-tenant: a reads "):
        read(data)


def test_the_reader_does_not_ask_for_a_reference_of_a_failed_entry():
    data = built([entry("a", "failed")], partial="allow")
    assert [e.task for e in read(data)] == ["a"]


class RecordingIndexClient(IndexClient):
    def __init__(self, data: bytes):
        super().__init__(data)
        self.calls = []

    def get(self, reference, dest: Path, **options):
        self.calls.append((reference, dest.name, options))
        super().get(reference, dest)


def test_read_index_fetches_the_reference_it_was_given_with_its_deadline_and_progress():
    data, progress = built([entry("a")]), object()
    reference, client = index_reference(data), RecordingIndexClient(data)
    list(read_index(client, reference.model_dump(), TENANT, deadline=7.5, progress=progress))
    assert client.calls == [(reference, "index.jsonl", {"deadline": 7.5, "progress": progress})]


def test_read_index_passes_no_deadline_and_no_progress_by_default():
    data = built([])
    client = RecordingIndexClient(data)
    list(read_index(client, index_reference(data), TENANT))
    assert client.calls[0][2] == {"deadline": None, "progress": None}


def test_a_schema_violation_carries_the_whole_validation_error_on_one_line():
    bad = {"status": "seen", "task": "b"}
    with pytest.raises(ValidationError) as expected:
        IndexEntry.model_validate(bad)
    detail = " ".join(str(expected.value).split())
    assert " " in detail
    with pytest.raises(Refused) as raised:
        read(built([entry("a")]) + b'{"status":"seen","task":"b"}\n')
    assert str(raised.value) == f"schema-violation: line 3: {detail}"


def test_open_results_goes_on_when_the_consumer_already_removed_the_file(tmp_path):
    results = open_results(ResultClient(), [entry("a"), entry("b")], tmp_path)
    _, first = next(results)
    first.unlink()
    _, second = next(results)
    assert second == tmp_path / "b.result.xml"
