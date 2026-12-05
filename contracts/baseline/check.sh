#!/usr/bin/env bash
# Baseline contract loader: validates one report, soak result or timetable against its schema and the rules of README.md.
# Usage: check.sh <file> [--as report|soak|timetable]. Exit 0 valid, 1 invalid with "reason: <code>: <detail>" on stderr, 2 usage.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

exec uv run --frozen --quiet --project "$here/../.." python "$here/check.py" "$@"
