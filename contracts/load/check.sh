#!/usr/bin/env bash
# Load contract loader: validates one scenario, ledger or output file against its schema.
# Usage: check.sh <file> [--as NAME]. Exit 0 valid, 1 invalid with "reason: <code>: <path>: <detail>" on stderr, 2 usage.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

[ $# -ge 1 ] && [ -f "$1" ] || { echo "usage: check.sh <file> [--as NAME]" >&2; exit 2; }
exec uv run --frozen --quiet --project "$here/../.." python -m dsy_loadgen.contract --check "$@"
