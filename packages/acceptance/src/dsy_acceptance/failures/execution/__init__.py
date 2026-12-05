"""The execution scenarios of the failure catalogue: a worker pod that dies, restarts or is rolled,
a scheduler that restarts, memory in three shapes, rollouts with open jobs and node loss.

`surfaces` reads the live platform, `worker` drives the worker scenarios, and each scenario ends in
one record under the run folder of `just failures`.
"""
