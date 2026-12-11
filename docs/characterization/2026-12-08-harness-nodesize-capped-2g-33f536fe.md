# nodesize-capped-2g on harness, wsl-8c-20g, 2026-12-08

Kind: **baseline**. Flags: `single_run`, `shared_daemon`.

## Header

| Field | Value |
| --- | --- |
| run | `2026-12-08-harness-nodesize-capped-2g-33f536fe` |
| git sha | `33f536fe4578bffccd7a9e38f042eb4e2da594d1` |
| versions hash | `e0d2947313f028133c6033acda7610866e587733b28a9b48f77792f335452b00` |
| preset | harness, no preset file |
| nodes | none |
| load | in-flight-100, fixed, `f8e6ebee960c2a68cef44a597c2680e1eb8af30691ecddaa4b92bf2424718da2` |
| host class | wsl-8c-20g |
| host | AMD Ryzen 5 7500F 6-Core Processor, 8 cores, 20002 MiB, kernel 6.6.87.2-microsoft-standard-WSL2, WSL yes |
| allocatable | 8000 millicores, 20002 MiB |
| slots | workflow 1, activity 1 |
| caps | in_flight 100 |
| quotas | jobs 100000 |
| heartbeat | 30 s |
| checkpoint interval | 30 s |
| scenario | `f8e6ebee960c2a68cef44a597c2680e1eb8af30691ecddaa4b92bf2424718da2`, seeds 1 |
| cache state | cold |
| quiet check | failed; 5 containers of other work ran on the daemon |
| rehearsal | no |

## Measurements

| Measurement | Unit | n | p50 | p90 | p99 | max | Query |
| --- | --- | --- | --- | --- | --- | --- | --- |
| end_to_end_s | s | 99950 | 3.684862 | 6.169827 | 8.084101 | 35.000287 | `ledger:end_to_end` |

## Repeats

1 run(s), median run 1, spread 0%.

## Comparison

No previous baseline of this preset and host class.

## Node-size rows

| Variant | Result | Jobs/s | Peak memory MiB | Peak disk MiB | First limit | Reason |
| --- | --- | --- | --- | --- | --- | --- |
| temporal 2 GiB, both cache keys capped | completed | 26.16 | 659.5 | 3462.8 | - | - |

## Invariants

No job lost: yes. No job doubled: yes. Caps hold: yes.
