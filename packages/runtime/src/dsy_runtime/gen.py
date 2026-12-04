"""Generates the workload and checkpoint contract schemas from the models and checks the committed.

Usage: python -m dsy_runtime.gen [--check] [--root DIR]
"""

import argparse
import json
import sys
from pathlib import Path

from .checkpoint_models import FILES as CHECKPOINT_FILES
from .models import FILES as WORKLOAD_FILES

FILES = {
    **{name: (*entry, "workload") for name, entry in WORKLOAD_FILES.items()},
    **{name: (*entry, "checkpoint") for name, entry in CHECKPOINT_FILES.items()},
}

REPO_ROOT = Path(__file__).resolve().parents[4]


def render(name: str) -> str:
    model, _, contract = FILES[name]
    schema = model.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = f"urn:dsy:schema:{contract}:{name}:1"
    schema["title"] = f"contracts/{contract} {name}"
    return json.dumps(schema, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dsy_runtime.gen")
    parser.add_argument("--check", action="store_true", help="fail when a committed schema differs")
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    args = parser.parse_args(argv)

    rc = 0
    for name, (_, relative, _) in FILES.items():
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
