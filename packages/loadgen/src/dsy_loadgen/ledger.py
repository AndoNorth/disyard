"""The ledger of a run: JSON Lines, append-only, one directory per run on the host.

A `run` or `request` line is on disk when `append` returns, so a request exists before the call
that carries it is sent. Every other line is flushed within `FLUSH_INTERVAL_S`. A line cut by a
crash is the last line of the file, and the reader reports it and reads the lines before it.
"""

import hashlib
import json
import os
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

from pydantic import ValidationError

from .models import CallLine, EntryLine, Ledger, RequestLine

FLUSH_INTERVAL_S = 1.0
FLUSH_AT_ONCE = frozenset({"run", "request"})
LEDGER_FILE = "ledger.jsonl"
SCENARIO_FILE = "scenario.json"
CONTROLS_DIR = "controls"


class LedgerError(Exception):
    """A line that is not the last one does not parse, so the ledger is damaged."""


def state_dir() -> Path:
    """`$DSY_LOAD_STATE`, else `$XDG_STATE_HOME/dsy-load`, else `~/.local/state/dsy-load`."""
    if override := os.environ.get("DSY_LOAD_STATE"):
        return Path(override)
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(base) / "dsy-load"


class RunDir:
    """The directory of one run: `ledger.jsonl`, `scenario.json` and `controls/<n>.ids`."""

    def __init__(self, run_id: str, root: Path | None = None):
        self.run_id = run_id
        self.path = (root or state_dir()) / run_id

    @property
    def ledger(self) -> Path:
        return self.path / LEDGER_FILE

    @property
    def scenario(self) -> Path:
        return self.path / SCENARIO_FILE

    def create(self) -> "RunDir":
        (self.path / CONTROLS_DIR).mkdir(parents=True, exist_ok=True)
        return self

    def write_scenario(self, document: dict) -> str:
        """Writes the copy of the scenario that the run reads back, once, and returns its sha256.

        A second call with the same document is a no-op, so a resumed run passes, and a second
        call with another document is refused."""
        data = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
        digest = hashlib.sha256(data).hexdigest()
        if self.scenario.exists():
            if hashlib.sha256(self.scenario.read_bytes()).hexdigest() != digest:
                raise LedgerError(f"{self.scenario} holds another scenario than this run's")
            return digest
        self.create()
        self.scenario.write_bytes(data)
        return digest

    def write_ids(self, number: int, ids: list[str]) -> tuple[str, str]:
        """Writes `controls/<number>.ids`, one id per line, and returns its path and sha256."""
        data = "".join(f"{i}\n" for i in ids).encode()
        relative = f"{CONTROLS_DIR}/{number}.ids"
        self.create()
        (self.path / relative).write_bytes(data)
        return relative, hashlib.sha256(data).hexdigest()


class LedgerWriter:
    """Appends lines to a file object in binary mode and flushes them as the module says."""

    def __init__(self, file: BinaryIO, interval_s: float = FLUSH_INTERVAL_S):
        self._file = file
        self._lock = threading.Lock()
        self._dirty = False
        self._stop = threading.Event()
        self._interval_s = interval_s
        self._thread = threading.Thread(target=self._flusher, daemon=True, name="ledger-flush")
        self._thread.start()

    @classmethod
    def open(cls, path: Path, interval_s: float = FLUSH_INTERVAL_S) -> "LedgerWriter":
        path.parent.mkdir(parents=True, exist_ok=True)
        return cls(path.open("ab"), interval_s)

    def append(self, line) -> None:
        data = (line.model_dump_json(exclude_none=True) + "\n").encode()
        with self._lock:
            self._file.write(data)
            self._dirty = True
            if line.kind in FLUSH_AT_ONCE:
                self._flush()

    def flush(self) -> None:
        with self._lock:
            self._flush()

    def _flush(self) -> None:
        if self._dirty:
            self._file.flush()
            self._dirty = False

    def _flusher(self) -> None:
        while not self._stop.wait(self._interval_s):
            self.flush()

    def close(self) -> None:
        self._stop.set()
        self._thread.join()
        with self._lock:
            self._flush()
            self._file.close()

    def __enter__(self) -> "LedgerWriter":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


class Reading:
    """The lines of a ledger file, in order. After iteration, `truncated` holds the text of a
    last line that a crash cut, or None."""

    def __init__(self, path: Path):
        self.path = path
        self.truncated: str | None = None

    def __iter__(self) -> Iterator:
        self.truncated = None
        with self.path.open("rb") as file:
            pending = file.readline()
            while pending:
                following = file.readline()
                text = pending.decode(errors="replace")
                if not pending.endswith(b"\n") and not following:
                    # Only the last line can lack its newline: it parses, or a crash cut it.
                    try:
                        yield self._parse(text)
                    except LedgerError:
                        self.truncated = text
                    return
                if text.strip():
                    yield self._parse(text)
                pending = following

    def _parse(self, text: str):
        try:
            return Ledger.model_validate_json(text).root
        except ValidationError as error:
            raise LedgerError(f"{self.path}: a line does not parse: {text[:80]!r}") from error


def read(path: Path) -> tuple[list, str | None]:
    """Every complete line of the ledger, and the text of the line a crash cut, if any."""
    reading = Reading(path)
    lines = list(reading)
    return lines, reading.truncated


@dataclass
class Batch:
    """The lines of one batch key: its requests, the end of each call and its entries."""

    batch_key: str
    requests: list[RequestLine] = field(default_factory=list)
    calls: list[CallLine] = field(default_factory=list)
    entries: list[EntryLine] = field(default_factory=list)


def batches(lines) -> Iterator[Batch]:
    """The `request`, `call` and `entry` lines grouped by batch key, in the order each key first
    appears. A `call` line joins the batch of the request with its call id."""
    found: dict[str, Batch] = {}
    key_of_call: dict[str, str] = {}
    for line in lines:
        if line.kind == "request":
            key_of_call[line.call_id] = line.batch_key
            found.setdefault(line.batch_key, Batch(line.batch_key)).requests.append(line)
        elif line.kind == "entry":
            found.setdefault(line.batch_key, Batch(line.batch_key)).entries.append(line)
        elif line.kind == "call" and line.call_id in key_of_call:
            found[key_of_call[line.call_id]].calls.append(line)
    yield from found.values()
