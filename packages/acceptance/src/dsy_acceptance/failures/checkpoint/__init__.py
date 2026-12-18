"""The checkpoint scenarios of the failure catalogue (`ckpt_` ids), each run by
`just failures -k <id>` on the running cluster under the cluster lock and ending in one record.

`wrapped` gives #18's six scenarios their records, and `variants` holds the five that only the
failure library can make: an engine outage, a rollout, random kills, a pause with Temporal down
and a state layout change under load.
"""
