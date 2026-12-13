#!/usr/bin/env bash
# The characterization points: runs one point of dsy_characterize, or every point, against the running cluster.
#   characterize.sh [--repeats N] [<point>]   a point, three repeats by default; no point runs them all, except nodesize-platform:
#                                             it runs once for 16 hours, holds the lock that long and starts only when named
#   characterize.sh --list                    every registered point; needs no cluster
#   characterize.sh render <report.json>      writes the Markdown of a report beside it; needs no cluster
#   characterize.sh check [<folder>]          checks the committed reports (scripts/check-characterization.sh)
# The raw data of a run lands in a folder under $DSY_CHARACTERIZE_DATA (default ~/.local/share/disyard/characterize), never in
# the working copy. Every run is marked with Grafana annotations tagged characterize.
# Exit 0 the raw data was written, 2 usage, 3 a point is not implemented yet, 4 refused: the cluster lock was not taken
# in time, the dispatch API is not ready, or the preflight failed.
# The render and check forms exit as `report.cli` does: 0 done, 1 a report fails the check, 2 usage.
# A caller that holds the cluster lock for several runs sets DSY_CLUSTER_LOCK_HELD, which this script then does not take.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [ "${1:-}" = --list ] && [ $# -eq 1 ]; then
    exec uv run --frozen python -m dsy_characterize --list
fi

case "${1:-}" in
    check) shift; exec scripts/check-characterization.sh "$@" ;;
    render) exec uv run --frozen python -m dsy_characterize.report.cli "$@" ;;
esac

# Usage is judged before the lock, so a mistyped point never waits behind another run.
uv run --frozen python -m dsy_characterize.report --validate "$@"

# shellcheck source=/dev/null
source scripts/cluster/lock.sh
cluster_lock 4

exec uv run --frozen python -m dsy_characterize.report "$@"
