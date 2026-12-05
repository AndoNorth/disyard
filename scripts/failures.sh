#!/usr/bin/env bash
# The failure scenarios: will run the catalogue ids of contracts/scenario against the running cluster.
# A stub for now. It takes the cluster lock the way scripts/e2e.sh does, so a caller that queues
# behind another run gets the same exit 4, and then exits 3.
# Exit 3 not implemented, 4 refused: the cluster lock was not taken in time.
# A caller that holds the cluster lock for several runs sets DSY_CLUSTER_LOCK_HELD, which this script then does not take.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# shellcheck source=/dev/null
source scripts/cluster/lock.sh
cluster_lock 4

echo "not implemented: owned by #1013" >&2
exit 3
