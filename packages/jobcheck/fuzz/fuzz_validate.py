"""Coverage-guided fuzz target of the job document validator: scripts/fuzz.sh runs it.

`validate` takes the bytes of a submitted document, the one parser that meets untrusted input.
Its contract is a Report for any bytes and never a traceback, and any exception here is a finding.
"""

import json
import sys
from pathlib import Path

import atheris

with atheris.instrument_imports():
    from dsy_jobcheck import StaticResolver, validate
    from dsy_jobdoc.profile_files import load_profile

REPO_ROOT = Path(__file__).resolve().parents[3]
PROFILE = load_profile("ci", REPO_ROOT)
RESOLVER = StaticResolver(
    json.loads((REPO_ROOT / "contracts/job/vectors/resolver.json").read_text())
)


def one_input(data: bytes) -> None:
    report = validate(data, PROFILE, RESOLVER)
    assert report.ok == (not report.issues)


def main() -> None:
    atheris.Setup(sys.argv, one_input)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
