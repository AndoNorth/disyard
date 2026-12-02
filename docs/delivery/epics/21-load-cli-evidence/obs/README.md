# Observability export of the load exit test

The data of the observability stack for the third cluster session of the exit test, exported before `just nuke` so the profiling of the slow findings (#944, #945, #939) can use it after the cluster is gone.
The stack was on (`DSY_OBS=on`) for the whole session, and Prometheus kept every sample from the first scrape at 18:27 UTC to the export at 23:58 UTC.
This note records what was exported and what it shows, and does not diagnose or fix anything.

## Time ranges

All times are UTC on 2026-12-01.

| Range | From | To | What ran |
| --- | --- | --- | --- |
| Whole session | 18:27 | 23:58 | both pytest runs, [the run log](../logs/exit-test-single-run.log) and [the first run](../logs/exit-test-first-run-step-6-timeout.log) |
| First run | 18:30 | 21:15 | steps 1 to 13, which ended with step 6 on a harness timeout |
| Single full run | 21:22 | 23:57 | all 13 steps, 13 passed |
| Step 6 (`mixed`) of the single run | 21:27 | 22:42 | 100 jobs, 75 minutes from the first call to the end of its `reconcile --wait` |
| Step 12 (100,000-entry call) of the single run | 22:57:51 | 23:17:08 | the call, accepted in 1,157.7 s; the cancel was at 23:31:20 and the run ended at 23:40:38 |

## Screenshots

Taken with `chrome-devtools-axi` on the `disyard` browser instance, at 1600 px wide and the full height of the dashboard.

| File | Shows |
| --- | --- |
| [characterization-whole-window.png](characterization-whole-window.png) | the `characterization` dashboard over the whole session: the quantiles and buckets of `dsy_dispatch_submit_seconds`, `dsy_admission_wait_seconds`, `dsy_admission_snapshot_seconds`, `dsy_worker_task_seconds`, `dsy_workflow_job_seconds` and `dsy_placement_place_seconds`, the Throughput row and the Saturation row |
| [characterization-step-6-mixed.png](characterization-step-6-mixed.png) | the same dashboard from 21:27 to 22:43, the `mixed` run |
| [characterization-step-12-call-100k.png](characterization-step-12-call-100k.png) | the same dashboard from 22:57 to 23:41, the 100,000-entry call, its cancel and the drain |
| [cluster-health-whole-window.png](cluster-health-whole-window.png) | the `cluster-health` dashboard over the whole session: memory and CPU by node (cAdvisor), pods not running, restarts and memory by namespace |
| [pyroscope-dispatch-step-12-cpu.png](pyroscope-dispatch-step-12-cpu.png) | the Pyroscope top table and flame graph of `process_cpu` for `service_name="dsy.dispatch"` from 22:57:51 to 23:17:08, the 100,000-entry call |

The `dsy_event_bytes`, `dsy_workflow_history_events` and heartbeat panels are on the same dashboard.
The three Pyroscope services that matter for the call are exported as flame graph JSON in [pyroscope/](pyroscope/): `dsy.dispatch`, `dsy.admission` and `dsy.workflow`.

## Raw data

[prometheus/](prometheus/) holds one JSON file for each series, the answer of `query_range` over 18:27 to 23:58 UTC at a 30 s step.
Each file has the PromQL in `query`, the `start`, `end` and `step_s`, and the Prometheus `result`, so it can be replayed on a new cluster.
The queries went through the Grafana datasource proxy (`/api/datasources/proxy/uid/prometheus/api/v1/query_range`).

| Files | Series |
| --- | --- |
| `dsy_{dispatch_submit,admission_wait,admission_snapshot,worker_task,workflow_job,placement_place}_seconds_{p50,p95,p99,rate}.json` | the three quantiles and the observation rate of each histogram, over `rate(...[2m])` |
| `throughput_*.json` | dispatch jobs, admitted jobs, placement decisions, worker tasks and workflow jobs per second, with the labels of the dashboard |
| `saturation_*.json` | live jobs and the caps, intake backlog by queue, placement snapshot age, dispatch outbox, resumes waiting, unschedulable placements |
| `node_*.json`, `namespace_*.json` | CPU in cores and working-set memory by node and by namespace, the sum of CPU, and the allocatable CPU |
| `pod_cpu_cores_top15.json`, `pod_memory_working_set_bytes_top15.json`, `pod_cpu_throttled_ratio_top15.json` | the 15 largest pods by CPU, by memory and by the share of CFS periods that were throttled |

[pyroscope/](pyroscope/) holds the `flamegraph` of the `SelectMergeStacktraces` answer of the Pyroscope API (`process_cpu`, `maxNodes` 2048) for the window of step 12, with its `names` and `levels` and without the binary `tree` copy.

## What the data shows

These are readings, not a diagnosis.

- The host is not saturated.
  The sum of the container CPU of the cluster peaked at 3.16 cores of the 8 logical CPUs, and the busiest node (`dsy-worker`) at 2.79 cores of CPU and 3.08 GiB of memory.
  The load average over one minute peaked at 10.8 and averaged 2.7 over the session, ([cluster-health-whole-window.png](cluster-health-whole-window.png)).
- During the 100,000-entry call the dispatch pod ran at 0.46 cores on average (peak 0.49) and CFS throttled 86 percent of its periods on average (peak 92 percent).
  Its Pyroscope CPU total over the call is 9.18 CPU-minutes, and the largest self times are in `jsonschema` validation (`Validator.descend` 31.7 s, `Validator.evolve` 27.9 s), then `check_event`, `ListDumper.dump_list` and `JSONEncoder.iterencode`.
  The dispatch outbox (`dsy_dispatch_unpublished_jobs`) rose in a straight line to 97,436 unpublished jobs at the end of the call and drained after it.
- `dsy_dispatch_submit_seconds` holds one observation for the call, at its end, so its quantiles are one point, which reads about 30 min because the pinned buckets have no edge between 600 s and 1,800 s for the 1,158 s call.
- During `mixed` the simulate pool finished 0.016 tasks per second on average (one every 62 s, peak 0.122), and the placement snapshot age shows a sawtooth of up to 30 s ([characterization-step-6-mixed.png](characterization-step-6-mixed.png)).
  During the 100,000-entry call the simulate worker pod was throttled on 83 percent of its periods on average.
- `dsy_admission_wait_seconds` during the 100,000-entry call reached p50 2,250 s, p95 3,465 s and p99 3,573 s, from the accepted jobs waiting for admission against the cap of 1,000 live jobs.
- The `Container restarts by namespace` panel reads 9 restarts in `dsy-obs` over the session and none in `dsy-infra`, `dsy-control` and `dsy-workers`; the pod of those 9 restarts was not recorded before the teardown.
