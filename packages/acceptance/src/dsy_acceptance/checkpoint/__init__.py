"""The evidence harness of the checkpoint epic: scenarios that run `paced_sim` jobs on the running
cluster, inject a fault and read what the platform kept.

Run by `scripts/checkpoint-e2e.sh` from the repository root, which holds the cluster lock. The
scenarios live under `tests/checkpoint/` and build on the helpers of this package.
"""

# The simulated seconds of the job of every scenario and the pace and duty it runs at: PACE
# simulated seconds per real second, so the job lasts REAL_S real seconds, 10 minutes.
REAL_S = 600
PACE = 10
DUTY_PCT = 2
SIM_SECONDS = REAL_S * PACE
# Real seconds between two checkpoints of the guest. A guest beats every second, so the progress
# the platform holds follows the guest closely enough for the bound of the scenarios.
INTERVAL_S = 60
HEARTBEAT_EVERY = 1
# Where in the job a fault is injected, as a progress.
KILL_AT = 0.5
# The pytest-timeout method of the scenarios' tests. "signal" fails the test inside it, so the
# live block cancels the job the scenario submitted; the default "thread" ends the process at once,
# and the job goes on running.
TIMEOUT_METHOD = "signal"
