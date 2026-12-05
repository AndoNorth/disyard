#!/usr/bin/env bash
# Checkpoint contract loader: validates one CHECKPOINT line payload, a guest stderr file or layout.yaml.
# Usage: check.sh <file> [--as line|meta]. Exit 0 valid, 1 invalid with "reason: <code>: <detail>" on stderr, 2 usage.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

[ $# -ge 1 ] && [ -f "$1" ] || { echo "usage: check.sh <file> [--as line|meta]" >&2; exit 2; }
file=$1
shift
exec uv run --frozen --quiet --project "$here/../.." python -m dsy_runtime.checkpoint_contract --check "$file" "$@"
