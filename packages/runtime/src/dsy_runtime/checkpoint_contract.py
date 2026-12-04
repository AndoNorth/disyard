"""Loads one file of the checkpoint contract and checks it against the models and its neighbours.

Usage: python -m dsy_runtime.checkpoint_contract --check <file> [--as line|meta]
A .json file is the JSON after the word of one CHECKPOINT line, a .stderr file is guest stderr whose
CHECKPOINT lines must run from sequence 1 without a gap, and a .yaml file is layout.yaml.
Exit 0 valid, 1 invalid with "reason: <code>: <detail>" on stderr, 2 usage.
"""

import argparse
import json
import re
import sys
from pathlib import Path

import yaml
from pydantic import ValidationError

from .checkpoint_models import LINE, TEMP_SUFFIX, CheckpointLine, Layout
from .contract import Refused
from .models import CONTRACT

STAGING_CAP = "checkpoint"


def staging_cap() -> int:
    return yaml.safe_load((CONTRACT / "staging.yaml").read_text())["kind_caps"][STAGING_CAP]


def exit_classes() -> set[str]:
    pools = yaml.safe_load((CONTRACT / "exit-classes.yaml").read_text())["pools"]
    return {c["class"] for pool in pools.values() for c in pool["classes"]}


def sorted_keys(pairs: list[tuple[str, object]]) -> dict:
    keys = [key for key, _ in pairs]
    if keys != sorted(keys):
        raise Refused("bad-line", f"the keys {keys} are not in sorted order")
    return dict(pairs)


def check_path(path: str) -> None:
    parts = path.split("/")
    if path.startswith("/") or ".." in parts or "" in parts or "." in parts:
        raise Refused("path-not-relative", f"{path!r} is not a clean path below /ckpt")
    if path.endswith(TEMP_SUFFIX) or parts[-1].startswith(".stop"):
        raise Refused("path-not-relative", f"{path!r} names a temp file or the stop marker")


def parse_payload(text: str) -> CheckpointLine:
    """The line model of the JSON of one line, compact with sorted keys."""
    if re.search(r"\s", text):
        raise Refused("bad-line", "the JSON of a CHECKPOINT line has whitespace")
    try:
        document = json.loads(text, object_pairs_hook=sorted_keys)
    except json.JSONDecodeError as error:
        raise Refused("bad-line", f"the JSON of a CHECKPOINT line is broken: {error}") from error
    if isinstance(document, dict) and isinstance(document.get("path"), str):
        check_path(document["path"])
    try:
        return CheckpointLine.model_validate(document)
    except ValidationError as error:
        raise Refused("schema-violation", " ".join(str(error).split())) from error


def parse_line(line: str) -> CheckpointLine | None:
    """The parsed line, None for a line that is not a CHECKPOINT line, Refused for a broken one."""
    if not line.startswith("CHECKPOINT"):
        return None
    match = LINE.fullmatch(line)
    if match is None:
        raise Refused("bad-line", f"{line[:80]!r} does not match the CHECKPOINT pattern")
    return parse_payload(match.group(1))


def check_stderr(text: str) -> None:
    expected = 1
    for line in text.splitlines():
        parsed = parse_line(line)
        if parsed is None:
            continue
        if parsed.sequence != expected:
            raise Refused(
                "sequence-order", f"sequence {parsed.sequence} follows {expected - 1}, not 1 more"
            )
        expected += 1


def check_layout(document) -> None:
    try:
        layout = Layout.model_validate(document)
    except ValidationError as error:
        raise Refused("schema-violation", " ".join(str(error).split())) from error
    if not layout.stop_marker.startswith(f"{layout.mounts.checkpoint.path}/"):
        raise Refused("schema-violation", "the stop marker is not below the checkpoint mount")
    if layout.object_cap_bytes != staging_cap():
        raise Refused(
            "cap-mismatch",
            f"object_cap_bytes {layout.object_cap_bytes} is not the staging cap {staging_cap()}",
        )
    if layout.stopped_exit_class not in exit_classes():
        raise Refused(
            "unknown-exit-class", f"{layout.stopped_exit_class} is in no pool of the table"
        )


def check(path: Path, kind: str | None) -> None:
    """Raises Refused with the first rule that the file breaks."""
    text = path.read_text()
    if path.suffix == ".stderr" and kind is None:
        check_stderr(text)
    elif path.suffix == ".json" and kind in (None, "line"):
        parse_payload(text.rstrip("\n"))
    elif path.suffix in (".yaml", ".json") and kind in (None, "meta"):
        check_layout(yaml.safe_load(text))
    else:
        raise Refused("schema-violation", f"{path.name} cannot be read as {kind or path.suffix}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="checkpoint_contract", add_help=False)
    parser.add_argument("--check", type=Path, required=True)
    parser.add_argument("--as", dest="kind", choices=["line", "meta"])
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        print("usage: check.sh <file> [--as line|meta]", file=sys.stderr)
        return 2
    if not args.check.is_file():
        print("usage: check.sh <file> [--as line|meta]", file=sys.stderr)
        return 2
    try:
        check(args.check, args.kind)
    except yaml.YAMLError as error:
        print(f"reason: schema-violation: {' '.join(str(error).split())}", file=sys.stderr)
        return 1
    except Refused as refused:
        print(f"reason: {refused}", file=sys.stderr)
        return 1
    print(f"ok {args.check}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
