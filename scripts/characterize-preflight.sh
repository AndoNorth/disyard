#!/usr/bin/env bash
# Preflight of a characterization or soak run: prints the host header and one line per check.
# Takes no cluster lock, because it only reads; the run that follows takes it.
#   characterize-preflight.sh [--preset P] [--jobs N] [--run-hours H] [--export-hours H] [--json]
#   characterize-preflight.sh --record-smoke   run just smoke now and stamp its green, which the 24 h check reads
# DSY_PRESET names the preset when --preset is not given. Exit 0 passed, 2 usage, 4 refused with the findings named.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [ "${1:-}" = --record-smoke ]; then
    [ $# -eq 1 ] || { echo "usage: characterize-preflight.sh --record-smoke" >&2; exit 2; }
    # shellcheck source=/dev/null
    source scripts/lib/state.sh
    scripts/smoke.sh
    mkdir -p "$(state_dir)"
    touch "$(state_dir)/smoke.green"
    exit 0
fi

exec uv run --frozen python -m dsy_characterize.harness.preflight "$@"
