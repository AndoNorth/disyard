# E.3 compressed run record

The first run, 11 December, and the rerun with the loss and cap assertions, 18 December, are below.

## First run, 11 December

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

## Rerun with the loss and cap assertions, 18 December

Command: `nix develop -c just checkpoint-e2e -k compressed_30d` on the `ci` preset with observability on.
Result: 30 simulated days in 2,712 s, 29 kills of which 3 hard, 123 attempts of which 122 resumed from a checkpoint, 1,891 history events of 10,000, digest `1423ca3de08368e0` equal to the straight run's, the infrastructure cap unspent (10 of 10 retries left), and a largest lost progress of 0.0047 of the job against an allowance of 0.0583 (one 10 s interval plus one 60 s heartbeat period of the 1,200 s run).

How the loss is read: the time between the object store committing the checkpoint the takeover attempt resumed from and the kill, at the run's pace, to the second.
Heartbeat progress cannot show it, because the heartbeat details change only when a checkpoint is delivered, so the last beat always equals the checkpoint and reads a loss of zero.
The checkpoint is read at once after the kill, because the checkpoint client keeps only the newest two.
A graceful delete takes a final checkpoint after the kill and loses under a second of progress by this reading; each hard kill waits 5 s after the checkpoint that showed the day's progress, and lost 0.0045, 0.0047 and 0.0039 of the job (5.4, 5.6 and 4.7 s).

Runs before this one, none of them a platform failure:
1. the job passed but the loss was read from checkpoint metadata after the job, which had been pruned;
2. the same read at the next beat, also pruned;
3. the takeover attempt was looked for as a started attempt, but Temporal records an attempt only when it ends;
4. passed with every loss read as zero, which proved nothing, because kills landed on a checkpoint boundary and heartbeat progress equals the checkpoint;
5. failed the new check that some kill lost progress, with the same zero reading;
6. failed at day 1 because a second compressed job from an abandoned run held a slot;
7. the takeover was told by how the killed attempt ended, but a graceful delete ends `stopped` like each segment.

Scenario output:

```
job 213b3f3c-89e7-512b-953a-6b1f7fa967fd
day 1: killing pod simulate-worker-774574749-zt5nh gracefully at progress 0.033
day 1: lost 0.0001
day 2: killing pod simulate-worker-774574749-79fq8 gracefully at progress 0.067
day 2: lost 0.0000
day 3: killing pod simulate-worker-774574749-dtxz8 gracefully at progress 0.108
day 3: lost 0.0000
day 4: killing pod simulate-worker-774574749-kclcd gracefully at progress 0.133
day 4: lost 0.0004
day 5: killing pod simulate-worker-774574749-5c4w4 gracefully at progress 0.167
day 5: lost 0.0002
day 6: killing pod simulate-worker-774574749-h7vhd gracefully at progress 0.200
day 6: lost 0.0008
day 7: killing pod simulate-worker-774574749-96ftt gracefully at progress 0.233
day 7: lost 0.0000
day 8: killing pod simulate-worker-774574749-2kvxs gracefully at progress 0.267
day 8: lost 0.0005
day 9: killing pod simulate-worker-774574749-d8n54 hard at progress 0.300
day 9: lost 0.0045
day 10: killing pod simulate-worker-774574749-b5p28 gracefully at progress 0.342
day 10: lost 0.0001
day 11: killing pod simulate-worker-774574749-8bp2d gracefully at progress 0.367
day 11: lost 0.0006
day 12: killing pod simulate-worker-774574749-r8wfj gracefully at progress 0.400
day 12: lost 0.0005
day 13: killing pod simulate-worker-774574749-l2wdq gracefully at progress 0.433
day 13: lost 0.0004
day 14: killing pod simulate-worker-774574749-w89qg gracefully at progress 0.475
day 14: lost 0.0000
day 15: killing pod simulate-worker-774574749-x96m7 gracefully at progress 0.500
day 15: lost 0.0001
day 16: killing pod simulate-worker-774574749-shjhz gracefully at progress 0.542
day 16: lost 0.0001
day 17: killing pod simulate-worker-774574749-mnkvj gracefully at progress 0.575
day 17: lost 0.0000
day 18: killing pod simulate-worker-774574749-jj6sg gracefully at progress 0.600
day 18: lost 0.0006
day 19: killing pod simulate-worker-774574749-69gt8 hard at progress 0.633
day 19: lost 0.0047
day 20: killing pod simulate-worker-774574749-khwvx gracefully at progress 0.667
day 20: lost 0.0003
day 21: killing pod simulate-worker-774574749-f7977 gracefully at progress 0.700
day 21: lost 0.0003
day 22: killing pod simulate-worker-774574749-stdcg gracefully at progress 0.733
day 22: lost 0.0002
day 23: killing pod simulate-worker-774574749-nl9jw gracefully at progress 0.767
day 23: lost 0.0001
day 24: killing pod simulate-worker-774574749-tm77g gracefully at progress 0.808
day 24: lost 0.0002
day 25: killing pod simulate-worker-774574749-lnzh9 gracefully at progress 0.833
day 25: lost 0.0000
day 26: killing pod simulate-worker-774574749-n9fx9 gracefully at progress 0.867
day 26: lost 0.0007
day 27: killing pod simulate-worker-774574749-lc8lt gracefully at progress 0.900
day 27: lost 0.0008
day 28: killing pod simulate-worker-774574749-xwf48 gracefully at progress 0.933
day 28: lost 0.0007
day 29: killing pod simulate-worker-774574749-hd5f7 hard at progress 0.967
day 29: lost 0.0039
job succeeded after 2712 s, 29 kills, 3 hard
123 attempts, 122 resumed from a checkpoint
history 1891 events of 10000
largest lost progress 0.0047 of 29 kills, allowed 0.0583
infrastructure retries left 10 of 10
digest 1423ca3de08368e0
```
