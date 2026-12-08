"""Where the raw data of a run lands: a folder under the data directory, never in the working copy.

Raw series are large and belong to one host, so they are not committed; only the report made from
them is (docs/characterization/).
"""

import json
import os
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

# This file is packages/characterize/src/dsy_characterize/report/layout.py.
WORKING_COPY = Path(__file__).resolve().parents[5]
DATA_ENV = "DSY_CHARACTERIZE_DATA"


class RawPathError(Exception):
    """A raw-data path that lies inside the working copy."""


def data_dir(env: dict[str, str] | None = None) -> Path:
    """`$DSY_CHARACTERIZE_DATA`, else `$XDG_DATA_HOME/disyard/characterize`, else
    `~/.local/share/disyard/characterize`."""
    env = os.environ if env is None else env
    if override := env.get(DATA_ENV):
        return Path(override).expanduser()
    base = env.get("XDG_DATA_HOME") or Path.home() / ".local/share"
    return Path(base) / "disyard/characterize"


def refuse_in_working_copy(path: Path, working_copy: Path = WORKING_COPY) -> Path:
    """The resolved `path`, or `RawPathError` when it is the working copy or below it.

    Resolving first makes a symlink or `..` that leads back into the repository count as inside."""
    resolved = path.expanduser().resolve()
    root = working_copy.resolve()
    if resolved == root or root in resolved.parents:
        raise RawPathError(
            f"raw data goes outside the working copy, not to {resolved}; "
            f"set {DATA_ENV} to a folder elsewhere"
        )
    return resolved


class RunFolder:
    """The folder of one run: `window.json`, `series/<name>.json`, `memory_events.jsonl`,
    `raw.json` and `measurements.json`."""

    def __init__(self, data: Path, run_id: str, working_copy: Path = WORKING_COPY):
        self.path = refuse_in_working_copy(data / run_id, working_copy)

    def create(self) -> "RunFolder":
        self.path.mkdir(parents=True, exist_ok=False)
        (self.path / "series").mkdir()
        return self

    def write_json(self, relative: str, document: Any) -> Path:
        target = self.path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(jsonable(document), indent=1, sort_keys=True) + "\n")
        return target

    def append_line(self, relative: str, document: Any) -> None:
        with (self.path / relative).open("a") as out:
            out.write(json.dumps(jsonable(document), sort_keys=True) + "\n")


def jsonable(value: Any) -> Any:
    """A dataclass or pydantic model as plain data; anything else JSON cannot hold raises."""
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [jsonable(v) for v in value]
    return value
