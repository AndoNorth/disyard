"""The line parser classifies every vector of contracts/checkpoint and reads a split line once."""

from pathlib import Path

import pytest
from dsy_runtime.checkpoint_parser import (
    Checkpoint,
    Heartbeat,
    LineParser,
    Malformed,
    Output,
)

ROOT = Path(__file__).resolve().parents[3]
VECTORS = ROOT / "contracts/checkpoint/vectors"
INVALID_LINES = sorted(VECTORS.glob("line/invalid/*/*.json"))
INVALID_STDERR = sorted(VECTORS.glob("stderr/invalid/*/*.stderr"))
VALID_STDERR = sorted(VECTORS.glob("stderr/valid/*.stderr"))


def events(data: bytes) -> list:
    parser = LineParser()
    return [*parser.feed(data), *parser.close()]


def vector_id(path: Path) -> str:
    return str(path.relative_to(VECTORS))


@pytest.mark.parametrize("path", INVALID_LINES, ids=vector_id)
def test_an_invalid_line_vector_is_malformed_for_the_reason_of_its_directory(path):
    [event] = events(b"CHECKPOINT " + path.read_bytes())
    assert isinstance(event, Malformed)
    assert event.reason.startswith(f"{path.parent.name}:")
    assert event.classified() == (
        "checkpoint_line_malformed",
        False,
        f"checkpoint_line_malformed: {event.reason}",
    )


@pytest.mark.parametrize("path", INVALID_STDERR, ids=vector_id)
def test_an_invalid_stderr_vector_has_a_malformed_line_for_the_reason_of_its_directory(path):
    malformed = [e for e in events(path.read_bytes()) if isinstance(e, Malformed)]
    assert malformed, "no line was rejected"
    assert malformed[0].reason.startswith(f"{path.parent.name}:")


@pytest.mark.parametrize("path", VALID_STDERR, ids=vector_id)
def test_a_valid_stderr_vector_has_no_malformed_line(path):
    assert not [e for e in events(path.read_bytes()) if isinstance(e, Malformed)]


def test_the_three_kinds_of_line_are_separated():
    got = events((VECTORS / "stderr/valid/two-checkpoints.stderr").read_bytes())
    assert [type(e) for e in got] == [Output, Heartbeat, Checkpoint, Output, Checkpoint]
    assert got[1].beat["progress"] == 0.1
    assert [e.line.progress for e in got if isinstance(e, Checkpoint)] == [0.2, 0.4]


def test_a_line_split_across_two_reads_is_parsed_once():
    data = (VECTORS / "stderr/valid/two-checkpoints.stderr").read_bytes()
    whole = events(data)
    for cut in range(1, len(data)):
        parser = LineParser()
        split = [*parser.feed(data[:cut]), *parser.feed(data[cut:]), *parser.close()]
        assert split == whole, cut


def test_a_multibyte_character_split_between_reads_is_kept():
    parser = LineParser()
    raw = "guest says é\n".encode()
    cut = raw.index(b"\xc3") + 1
    got = [*parser.feed(raw[:cut]), *parser.feed(raw[cut:])]
    assert got == [Output("guest says é")]


def test_a_last_line_without_a_newline_is_read_on_close():
    line = (VECTORS / "line/valid/first.json").read_bytes().rstrip(b"\n")
    parser = LineParser()
    assert list(parser.feed(b"CHECKPOINT " + line)) == []
    [event] = parser.close()
    assert isinstance(event, Checkpoint) and event.line.sequence == 1


def test_a_broken_heartbeat_is_free_output_as_in_the_runtime():
    assert events(b'HEARTBEAT {"progress": 7}\n') == [Output('HEARTBEAT {"progress": 7}')]


def test_a_run_of_bytes_with_no_newline_is_cut_instead_of_buffered():
    parser = LineParser()
    got = list(parser.feed(b"x" * 100_000))
    assert got and all(isinstance(e, Output) for e in got)
    assert sum(len(e.text) for e in got) < 100_000
    assert [e.text for e in parser.close()] != []
