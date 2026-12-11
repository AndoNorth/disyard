# E.3 compressed run record

Command: `nix develop -c just checkpoint-e2e -k compressed_30d` on the `ci` preset with observability on, one pass.
Pass line: 30 simulated days in under 3,600 s, at least 29 kills, `succeeded`, summary equal to the straight run's, history under 10,000 events.

Result: 30 simulated days in 2,627 s, 29 kills of which 3 hard, 120 attempts of which 119 resumed from a checkpoint, 1,876 history events, digest `1423ca3de08368e0` equal to the host's straight run.

Settings: pace 2,160, checkpoint interval 10 s, segment 10 s (6 simulated hours), 3 retries, whole-run timeout 7,200 s.

Scenario output:

```
scripts/checkpoint-e2e.sh -k compressed_30d
job 6091a8a5-9133-503b-8481-bf3875bb8336
day 1: killing pod simulate-worker-64f4f98658-59m4v gracefully at progress 0.033
day 2: killing pod simulate-worker-64f4f98658-7ztjb gracefully at progress 0.067
day 3: killing pod simulate-worker-64f4f98658-spgmp gracefully at progress 0.100
day 4: killing pod simulate-worker-64f4f98658-26wqc gracefully at progress 0.133
day 5: killing pod simulate-worker-64f4f98658-mnqff gracefully at progress 0.167
day 6: killing pod simulate-worker-64f4f98658-44cwv gracefully at progress 0.200
day 7: killing pod simulate-worker-64f4f98658-l9gd2 gracefully at progress 0.233
day 8: killing pod simulate-worker-64f4f98658-mbf8p gracefully at progress 0.267
day 9: killing pod simulate-worker-64f4f98658-75qtr hard at progress 0.300
day 10: killing pod simulate-worker-64f4f98658-5wkf4 gracefully at progress 0.333
day 11: killing pod simulate-worker-64f4f98658-vqsqr gracefully at progress 0.367
day 12: killing pod simulate-worker-64f4f98658-5pjrm gracefully at progress 0.400
day 13: killing pod simulate-worker-64f4f98658-x4zqw gracefully at progress 0.442
day 14: killing pod simulate-worker-64f4f98658-4s8q9 gracefully at progress 0.467
day 15: killing pod simulate-worker-64f4f98658-xhmhf gracefully at progress 0.500
day 16: killing pod simulate-worker-64f4f98658-hlllv gracefully at progress 0.533
day 17: killing pod simulate-worker-64f4f98658-bw9pc gracefully at progress 0.575
day 18: killing pod simulate-worker-64f4f98658-fwd99 gracefully at progress 0.600
day 19: killing pod simulate-worker-64f4f98658-vc2x7 hard at progress 0.633
day 20: killing pod simulate-worker-64f4f98658-mk4fp gracefully at progress 0.675
day 21: killing pod simulate-worker-64f4f98658-9gx2d gracefully at progress 0.708
day 22: killing pod simulate-worker-64f4f98658-m7pvj gracefully at progress 0.733
day 23: killing pod simulate-worker-64f4f98658-5s7fm gracefully at progress 0.767
day 24: killing pod simulate-worker-64f4f98658-p8lvh gracefully at progress 0.800
day 25: killing pod simulate-worker-64f4f98658-ljlgv gracefully at progress 0.833
day 26: killing pod simulate-worker-64f4f98658-pq8t8 gracefully at progress 0.867
day 27: killing pod simulate-worker-64f4f98658-554d6 gracefully at progress 0.900
day 28: killing pod simulate-worker-64f4f98658-sf4q2 gracefully at progress 0.933
day 29: killing pod simulate-worker-64f4f98658-7t9dg hard at progress 0.967
job succeeded after 2627 s, 29 kills, 3 hard
120 attempts, 119 resumed from a checkpoint
history 1876 events of 10000
digest 1423ca3de08368e0
.
1 passed in 2633.12s (0:43:53)
```
