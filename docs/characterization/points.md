# Characterization points

What each point measures, how, and where it falls short. A point runs with `just characterize <point>`; its reports are the dated files in this folder.

## throughput

Level 0 and level 1 jobs offered at a ladder of rates, with the simulate pool scaled to 2 slots and then to 1, each loaded and measured, and the pool put back at 1 slot. Two slots were first shown Ready at rest only, after the second pod of an earlier 410Mi slot was killed for memory; the 640Mi slot is loaded.
The first line of a run shows the pods Ready after the scale to 2 and the facts that decide whether a second pod fits a simulate node (the requests, any affinity, the node selector and the reason of a pod that stays Pending); the same facts are kept in `slot_fit.json` of the run folder.
A slot count whose pods do not come up Ready within ten minutes is recorded as a `not_run` row and its steps are skipped; a replica count that differs at the end of the run raises `slots_drifted`.

- Presets: `characterize-throughput-level0.yaml` and `characterize-throughput-level1.yaml`, one `points` entry per offered rate, seed 16.
- The saturation point is the first offered rate at which the achieved rate rose by less than 5 percent over the rate below it. The achieved rate is the jobs ended divided by the time from the first acceptance to the last end, read from the ledger. Where no step flattened, the highest rate is reported and the measurement's query says so.
- `burst-2k` drained 2,000 level 0 jobs in 2,235 s on `ci`, 1.12 s per job on one simulate slot; the report's `.detail.md` prints that figure beside the measured seconds per job at saturation. The two ran on different presets, so the comparison is informative only.
- Per step, backlog age (`approximate_backlog_age_seconds`) and CPU and memory (cAdvisor) over the step's window of the simulate, compile and aggregate pods, of every container of the cluster (`cluster_pods`) and of the root cgroup of every node (`cluster_nodes`), which adds the kernel, kubelet and container runtime. CPU is a 2 minute rate.
- A step's rate holds for about a minute at level 0 and about four minutes at level 1, so a rate that takes longer to drain is read from the whole drain.

## latency

Three loads of level 0 jobs on one simulate slot: the idle floor (one job every ten seconds), the saturation point (offered far above capacity) and half of the capacity the saturation step measured.
For each load the report gives count, p50, p90, p99 and max of submit to admitted (`dsy_admission_wait_seconds`), placement time (`dsy_placement_place_seconds`), task run time per pool (`dsy_worker_task_seconds`, successful attempts) and end to end per job from the ledger.

- End to end runs from the `created_at` to the `terminal_at` the API answers for each job. A step ends with `dsy-load reconcile --wait --times`, which keeps both on the job's first terminal `job` line. The time of the poll that saw a job ended is not used: that poll runs only after the step has sent its last job, so it would put every job of an idle step at the step's end. The throughput point's achieved rate and completion buckets read the same `terminal_at`.
- The three histograms have no sample values, so their percentiles are interpolated inside the bucket that holds them, `max` is the upper bound of the highest bucket that gained an observation and `stdev` is 0. Each measurement's query says so.
- Schedule-to-start per task is not a series. Temporal exposes the age of the oldest task of a queue, not the wait of each task, so the report's `.detail.md` states that and does not estimate it.

### What the throughput report shows about the binding pool

On `soak` a level 0 job saturates at 0.274 jobs/s on one simulate slot and on two (3.64 s per job), while the aggregate pod holds its 250m limit (0.250 cores at the median of the steps that saturate). The one aggregate slot, not the simulate pool, binds level 0 jobs, so a second simulate slot adds nothing there. Level 1 jobs, whose work is in the simulate pool, scale from 0.107 to 0.203 jobs/s with the second slot. The whole cluster's containers peak at 2.5 CPUs and 5.3 GiB and the nodes' root cgroups at 2.8 CPUs and 7.9 GiB, inside the 6 CPU and 20 GB envelope. The `soak-steady` and `soak-flood` presets are sized from the 0.274 jobs/s figure.
