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

## compile

One call of 100 level 0 jobs, then of 100 level 1 jobs (`characterize-compile-level0.yaml`, `characterize-compile-level1.yaml`), each over one shared bundle that carries a name of its own for the run. The first batch of a set is cold, since its compile key has never been built, and the second, over the same bundle, is warm.
All bundles carry the same workload library and lockfile, so the fixed list varies the entry shape (level 0 echo, level 1 `cpu_burn`) and not the dependency set or the size; a second dependency set is not measured.

- The first line of a run says which source counts builds per cache key. None does: `dsy_state_cache_misses` has no label and, in this cluster, is a gauge that `state-inputs` refreshes, so it can lag a batch. The compile pool exports no `dsy_worker_task_seconds` series, so a batch's builds are the compile cache entries it added. `compile_claim` holds one row per claimed key, so its rise gives the distinct keys a batch built and not the builds of one key. A labelled builds counter is therefore a revisit of the workflow lane (#12), and the cache-collapse criterion of the soak waits for it.
- Per batch the report gives the builds, the claim rows and cache entries added, the jobs per second, the build wall time (read only when a compile pool series exists, which this cluster does not export, so it is absent from the report), the CPU seconds per build (cAdvisor, divided by the builds; the pod's idle work is included), the compile pods' peak memory, the source bundle's size and the size of each live component (the artifact a compile-cache entry points at).
- A cold batch must build its key once, which is not above the compile slot count read from the Deployment; a warm batch builds none. A batch that breaks this is a failure report, through `caps_hold`.
- The cold and warm batches are told apart by the bundle name, never by clearing the cache.

## aggregate

One aggregate-only job over 1,000, 10,000 and 100,000 results (`characterize-aggregate.yaml` names the tenant). The results are generated fixtures put into the object store with 16 threads, so no simulate job runs; the index over them is built, uploaded and submitted as `dsy-load aggregate` does.

- Per size: the time per object put, the index build time, the job's duration from submit to its end status, the aggregate pod's peak memory and the rows per result (`dsy_worker_aggregate_rows_total` over `dsy_worker_aggregate_inputs_total`).
- 100,000 compile cache lookups are timed inside the database, as a loop of the statement `lookup_cache_entry` runs, and reported per lookup. The cache holds few entries, so this is the cost of the index probe and not of a large cache.
- The first size whose job ends at a limit of the aggregate pool stops the sweep: the pod killed for memory is `oom_killed`, and a job the worker stopped at the pool's deadline (an attempt counted `aggregate_timeout` in `dsy_worker_tasks_total` over the job's window) is `deadline_exceeded`. A job that fails in any other way raises and writes no report, because it is a broken fixture or pool and not a limit. The limit is named in the report's row and the larger sizes are `not_run`, with that reason.
- `DSY_P2_AGGREGATE_SIZES=1000,10000` runs only the sizes it lists, and the others are `not_run`, so a run can fit the time available. Run it with `--repeats 1`: each repeat puts the fixtures again.
- The report ends with one line on the automatic aggregate trigger: needed when the 100,000-result job costs more than the 158.6 s read of 100,000 jobs, not needed otherwise, and not decided when that size did not run or stopped at a limit, which the line names with the seconds the job ran.
- The fixtures stay in the object store until the reaper removes them.

## footprint

Memory and CPU of every long-lived component of the cluster, idle and under a load, the disk of each store, and what the Pyroscope agent costs.
The components are the Deployments, StatefulSets and DaemonSets of `dsy-control`, `dsy-infra`, `dsy-obs`, `dsy-workers`, `dsy-node-reader` and `kube-system`, listed from the cluster at run time with each one's request and limit as the running preset set them.
CPU is `rate(container_cpu_usage_seconds_total)` over one minute and memory is `container_memory_working_set_bytes`, both cAdvisor series summed over a component's pods; the kube-state-metrics labels are not needed because the cluster lists its own components.

- Three windows of one run: idle (300 s with nothing submitted), the load with the agent on, and the same load with the agent off. The load is level 0 jobs at half of the capacity of the newest latency report (`saturation_capacity_jobs_per_s`) for ten minutes, at least 30 jobs, on one simulate slot, from `characterize-footprint.yaml` with seed 16.
- The agent is off when `DSY_PYROSCOPE_ADDRESS` is removed from the environment of each instrumented Deployment, which rolls its pods; each is warmed with a burst before the second load, and the address is put back at the end of the run whatever happened. A run that is interrupted before that leaves the agents off, so the first thing to check after one is `kubectl set env --list` of the control-plane and worker Deployments.
- The profiling cost is the median of the load with the agent on minus the median with it off, per instrumented component, for CPU and memory. It is a measurement only without the `shared_daemon` flag; the report's `.detail.md` says whether the flag is set.
- Role totals (`control-plane`, `infra`, `obs`, `compile`, `simulate`, `aggregate`) and the whole cluster are read beside the CPU and memory each role is allotted by `deploy/presets/<preset>.yaml`, with the observability stack replacing the obs node, so the report shows where the 6 CPU and 18,944 MiB go.
- The disk of a store is `du` of its claim's directory in the node container, read when idle and again after the load: the kubelet reports no volume stats for a local-path claim.
- A component whose peak CPU or memory reached 80 percent of its limit in any window is named in the report as a candidate for a value PR of #2. No issue is filed by the run.
- Peaks are of samples taken every 15 s, so a spike shorter than that is not seen.

## caps

The quiet tenant (`steady`, standard class) and the flooding tenant (`flood`, bulk class) of the `soak` profile, each as its own scenario, with admission's own gauges and counters read for each step's window. The steps run in this order: `steady_alone` (60 jobs below the slot's rate), `flood_approach` (250 live jobs, a quarter of the global cap of 1,000), `flood_cap` (1,000 jobs, the cap) and then `flood_together` (1,100 jobs, above the flood's quota of 1,000) beside `steady_contended` (150 jobs offered above the slot's rate, so the standard class keeps a backlog while the bulk jobs wait).

- Presets: `characterize-caps-flood.yaml` and `characterize-caps-steady.yaml`. `DSY_CAPS_POINTS` (comma separated, from `alone`, `approach`, `cap`, `together`) sizes a run to the time available; a point it leaves out is a `not_run` entry of the raw data and a line of the `.detail.md`. The full ladder is about 2,500 jobs, 2.5 hours at the 0.27 jobs per second of one simulate slot.
- `caps_hold` is read from `dsy_admission_live_jobs` against `dsy_admission_cap_jobs{scope="global"}` and `dsy_admission_open_jobs` against the open cap, at the scrape interval. A step whose gauges were not read holds nothing: the report then states `caps_hold` false, and a step the load tool could not end clean, or one with a job that did not succeed, makes the report a failure report.
- The reserve gives every fifth grant to the lowest class that waits. It is read from `dsy_admission_admitted_total` over the window of `steady_contended`: held when the bulk class got 15 to 35 percent of the grants, the 20 percent of the reserve with what a window of a few hundred grants can tell apart.
- Admission wait is per priority class (`dsy_admission_wait_seconds` has no tenant label), which separates the two tenants because each has its own class. Tenant round-robin inside one class is therefore not measured, and the `long` job class cap (100) is not loaded: a long job holds its slot for hours, so that belongs to the soak.
- The `.detail.md` lists the caps and quotas the numbers argue for changing as input to a value PR of the tenancy profile, derived from the steps (for example throughput that did not rise between the approach and the cap). It files none.

## controlplane

One call of level 0 jobs per size (1,000, 10,000 and 100,000), submitted through the dispatch API, then one job cancelled at the full depth, then the whole batch, then a drain with `dsy-load reconcile --wait`. `DSY_CONTROLPLANE_SIZES` (from `n1000`, `n10000`, `n100000`) selects the sizes; one not run is recorded with its job count and the reason.

- Presets: `characterize-controlplane.yaml`.
- Accept time and the largest call come from the ledger; the `.detail.md` prints the accept time of 100,000 jobs beside the 145.3 s and 149.2 s of the load CLI exit test ([evidence](../delivery/epics/21-load-cli-evidence/final/README.md)), which ran on `ci`. The client sends each call as a chunked body of 16 KiB chunks and the API takes at most 100,000 entries in one call.
- Event rows per job and the insert rate of `accepted_job` are the gain of `n_tup_ins` in Postgres' statistics, which lag the inserts by about a second. History events are `dsy_workflow_history_events` per workflow that ran: a job cancelled before admission starts no workflow.
- Control delay at depth is the wall time of `dsy-load control cancel` for one job and for the batch while the batch is accepted and mostly unadmitted, beside the outbox gauges. Event ingest lag, pulls per second across the task queues and the age of the backlog (`approximate_backlog_age_seconds`, against the ledger's oldest accepted job) are read over the window.
- The cluster must be quiet at the end: live, open and paused jobs, the control outbox and the unpublished jobs all at 0 within 15 minutes, else the report says which gauge was not. A `lost`, `duplicated`, `unknown`, `stuck` or `unexpected` job in the reconcile makes the report a failure report.

## nodesize-platform

One saturating level 0 load through the dispatch API on preset `soak`, on the slots the preset sets, with observability on, for 16 hours or 100,000 jobs, whichever ends first; the rest is cancelled at the end and the reconcile counts it `stopped_expected`. It is the whole-platform row of the node-size table, so it runs once (`just characterize nodesize-platform` ignores `--repeats`, and a bare `just characterize` leaves it out) and holds the cluster lock for the whole 16 hours.

- Preset: `nodesize-platform.yaml`, level 0, `hold-depth` at 100 jobs in flight, the depth of the Temporal-only rows. At 0.274 jobs/s, the two-slot level 0 saturation of the throughput report, the window ends first, near 15,800 jobs.
- It reuses the soak runner's preflight, slot check (a moved slot count is an infrastructure abort), component monitor. It runs none of the soak's criteria export, because the 16 hours sit inside Temporal's 24 hour retention and the report reads `raw.json`, not that export. It scales the pools back to the preset's slots as the soak runner does, and changes nothing else about the preset or the slots.
- Each minute it reads host load and available memory and the working set of every pod; every 5 minutes the jobs ended; every 15 minutes the size of each store (the application database, the Temporal database, the object store and the broker) by `du` in its pod.
- Store growth is the least-squares slope of a store's size against the jobs ended, per 10,000 jobs, and the size at 100,000 jobs continues the line from the last reading. Both are estimates.
- The throughput of each quarter of the window comes from the ledger's `terminal_at` of each job, beside the host load per CPU and the available memory of the same quarter.
- The report is made by `python -m dsy_characterize.nodesize.platform_report <summary folder> docs/characterization`. It compares the jobs completed with 16 h times the two-slot rate of the newest soak throughput report and refuses a difference over 25 percent unless `--explain` gives the reason. A run that ended as an infrastructure abort makes no report.
- The row's peak memory is the highest peak of any one long-lived component, and its peak disk the highest peak of any one store; `.detail.md` lists each.
