#!/usr/bin/env bash
# The soak: runs the shakedown (30 minutes), the rehearsal (6 hours) or the weekend run (72 hours) against the running cluster.
#   soak.sh shakedown|rehearsal|run [--seed N]   takes the cluster lock for the run's whole length
#   soak.sh export [--ledger RUN_ID]...          exports the cluster's last hour, reading the named dsy-load ledgers, into a new run folder
#   soak.sh export <run folder>                  recomputes a run's result from its export alone; needs no cluster
#   soak.sh abort                                asks the run in progress to stop, recorded as an infrastructure abort
# The raw data of a run lands in a folder under $DSY_CHARACTERIZE_DATA (default ~/.local/share/disyard/characterize).
# Exit 0 the run completed and every criterion passed, 1 a criterion failed, 2 usage, 4 refused (the cluster lock is held
# and the holder is named, the preflight failed, `run` has no accepted baseline for the preset and host class or no
# usable patch template for the pause, or the Temporal retention is not longer than the 6 h between two exports),
# 5 aborted as infrastructure.
# A caller that holds the cluster lock for several runs sets DSY_CLUSTER_LOCK_HELD, which this script then does not take.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

soak() { uv run --frozen python -m dsy_characterize.soak.runner "$@"; }

case "${1:-}" in
    shakedown | rehearsal | run) ;;
    export | abort) exec uv run --frozen python -m dsy_characterize.soak.runner "$@" ;;
    *) echo "usage: soak.sh shakedown|rehearsal|run [--seed N] | export [<run folder> | --ledger RUN_ID...] | abort" >&2; exit 2 ;;
esac

# A held lock is judged before the wait, so a second run says who holds the cluster at once.
soak holders

# shellcheck source=/dev/null
source scripts/cluster/lock.sh
cluster_lock 4

exec uv run --frozen python -m dsy_characterize.soak.runner "$@"
