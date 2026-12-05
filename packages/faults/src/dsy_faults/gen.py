"""Generates the schemas of the scenario contract from the models and checks the committed ones.

Usage: python -m dsy_faults.gen [--check] [--root DIR]
"""

import argparse
import json
import sys
from pathlib import Path

from .bounds import REPO_ROOT
from .scenario import FILES, schema_path


def render(name: str) -> str:
    schema = FILES[name].model_json_schema(by_alias=True)
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = f"urn:dsy:schema:scenario:{name}:1"
    schema["title"] = f"contracts/scenario {name}"
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dsy_faults.gen")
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
