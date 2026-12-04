#!/usr/bin/env bash
# Scenario contract loader: validates one catalogue or one run record against its schema and the rules of README.md.
# Usage: check.sh <file> [--as catalogue|record]. Exit 0 valid, 1 invalid with "reason: <code>: <path>: <detail>" on stderr, 2 usage.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

[ $# -ge 1 ] && [ -f "$1" ] || { echo "usage: check.sh <file> [--as catalogue|record]" >&2; exit 2; }
file=$1
shift
exec uv run --frozen --quiet --project "$here/../.." python -m dsy_faults.contract --check "$file" "$@"
