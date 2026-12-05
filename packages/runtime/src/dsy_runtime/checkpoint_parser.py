"""The stderr of a checkpointing guest, read in chunks and split into its three kinds of line."""

import codecs
from collections.abc import Iterator
from dataclasses import dataclass

from .checkpoint_contract import parse_line
from .checkpoint_models import CheckpointLine
from .classify import Classified
from .contract import Refused, heartbeat
from .run import TAIL_BYTES

FAILURE_CLASS = "checkpoint_line_malformed"
# The longest line held while waiting for its end. Longer output is handed on in pieces of this
# size, as the runner does, so a guest that never prints a newline cannot grow the buffer.
MAX_LINE_BYTES = TAIL_BYTES


@dataclass(frozen=True)
class Heartbeat:
    beat: dict


@dataclass(frozen=True)
class Checkpoint:
    line: CheckpointLine


@dataclass(frozen=True)
class Output:
    """Any line that is neither a well-formed heartbeat nor a CHECKPOINT line."""

    text: str


@dataclass(frozen=True)
class Malformed:
    """A line that starts with CHECKPOINT and breaks the contract, or whose sequence skips."""

    text: str
    reason: str

    def classified(self) -> Classified:
        return Classified(FAILURE_CLASS, False, f"{FAILURE_CLASS}: {self.reason}")


Event = Heartbeat | Checkpoint | Output | Malformed


class LineParser:
    """Feed it the bytes of a guest's output as they are read; it yields each line once, when the
    line is complete. Checkpoint sequences must run from 1 by one within one parser, which is one
    attempt."""

    def __init__(self) -> None:
        self._decoder = codecs.getincrementaldecoder("utf-8")("replace")
        self._partial = ""
        self._expected = 1

    def feed(self, chunk: bytes) -> Iterator[Event]:
        self._partial += self._decoder.decode(chunk)
        *lines, self._partial = self._partial.split("\n")
        for line in lines:
            yield self._event(line)
        while len(self._partial.encode()) >= MAX_LINE_BYTES:
            piece, self._partial = self._partial[:MAX_LINE_BYTES], self._partial[MAX_LINE_BYTES:]
            yield self._event(piece)

    def close(self) -> Iterator[Event]:
        """The last line of an output that ends without a newline."""
        rest = self._partial + self._decoder.decode(b"", final=True)
        self._partial = ""
        if rest:
            yield self._event(rest)

    def _event(self, line: str) -> Event:
        line = line.rstrip("\r")
        try:
            parsed = parse_line(line)
        except Refused as refused:
            return Malformed(line[:80], str(refused))
        if parsed is not None:
            if parsed.sequence != self._expected:
                return Malformed(
                    line[:80],
                    f"sequence-order: sequence {parsed.sequence} follows {self._expected - 1}, "
                    "not 1 more",
                )
            self._expected += 1
            return Checkpoint(parsed)
        try:
            beat = heartbeat(line)
        except Refused:
            return Output(line)
        return Output(line) if beat is None else Heartbeat(beat)
