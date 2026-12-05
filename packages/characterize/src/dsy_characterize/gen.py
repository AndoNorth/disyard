"""Generates the report and soak result schemas of contracts/baseline from the models and checks
the committed ones. The timetable schema has no model and is written by hand.

Usage: python -m dsy_characterize.gen [--check] [--root DIR]
"""

import argparse
import json
import sys
from pathlib import Path

from .model import REPORT_SCHEMA, SOAK_SCHEMA, Report, SoakResult

REPO_ROOT = Path(__file__).resolve().parents[4]
FILES = {
    "report": (Report, REPORT_SCHEMA, "Characterization report"),
    "soak": (SoakResult, SOAK_SCHEMA, "Soak result"),
}


def schema_path(name: str) -> str:
    return f"contracts/baseline/{name}.schema.json"


def render(name: str) -> str:
    model, schema_id, title = FILES[name]
    schema = model.model_json_schema(by_alias=True)
    # The schema key has a default in the model so that a writer need not pass it, and a file
    # without it is not a baseline file.
    schema["required"] = ["schema", *(k for k in schema["required"] if k != "schema")]
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = schema_id
    schema["title"] = title
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dsy_characterize.gen")
    parser.add_argument("--check", action="store_true", help="fail when a committed schema differs")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)

    rc = 0
    for name in FILES:
        relative = schema_path(name)
        path = args.root / relative
        text = render(name)
        if not args.check:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        elif not path.is_file() or path.read_text() != text:
            print(f"drift: {relative}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
