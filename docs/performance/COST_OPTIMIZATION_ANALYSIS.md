# Cost Optimization Analysis (Phase 1, read-only)

Audit date: 2026-11-28. Prices are Sydney (ap-southeast-2) list prices used earlier in this engagement. Everything below is ESTIMATED from list prices unless stated; no invoice or Cost Explorer data was read (Cost Explorer API calls cost $0.01 each and this phase is $0).

## 1. Actual cost so far

| Item | Value | Label |
|---|---|---|
| Credits remaining (FREE plan) | $100.00 at check time (expire 2027-05-27) | VERIFIED |
| Billed cost | Not retrievable without a paid API call; credits show no decrement yet, consistent with billing lag or sub-cent usage | UNKNOWN |
| Earlier full-stack deployment | About $0.33/hr, about $8/day if left running (never left running long) | ESTIMATED |
| Two benchmark Fargate tasks | Roughly 0.14 + 0.28 per hour for a short run each, likely under $0.50 combined | ESTIMATED |
| Residual after teardown | ECR, S3 (638 MiB model plus bench files), Secrets Manager secret, 30-day log group: about $0.50/month | ESTIMATED |

Verified monthly run-rate right now: about $0.50 (residual storage only), nothing hourly.

## 2. Cost of a deployed stack

| Component | Hourly | Monthly (730 h) |
|---|---|---|
| Fargate 4 vCPU / 16 GB (0.04856 per vCPU-hr, 0.00532 per GB-hr) | $0.27936 | $203.9 |
| ALB base | $0.0252 | $18.4 |
| ALB LCU (light WebSocket) | about $0.008 | about $5.8 |
| Public IPv4 (2 on ALB plus 1 on task) at $0.005 | $0.015 | $10.9 |
| CloudFront, logs, secret, ECR, S3 | small | about $3 to $5 |
| Total | about $0.33 | about $243 to $245 |

The earlier "about $245/month" figure reproduces from these list prices. ESTIMATED.

Idle cost is the dominant issue: the relay has no scale-to-zero path (single always-on task), so cost per audio minute depends almost entirely on utilisation.

## 3. Candidate configurations

| Config | $/hr | $/month always-on | Capacity evidence | Verdict |
|---|---|---|---|---|
| Fargate 2 vCPU / 8 GB | 0.13968 | 102 | Falls behind real time at N=2 (wall 46 s vs 38 s), 2 of 9 streams lost finals at N=3 | Not recommended (per instructions and per data). |
| Fargate 4 vCPU / 16 GB | 0.27936 | 204 | Real-time throughput to N=3 (wall unchanged), falls behind at N=4. Tail first-word p95: 1.4 s (N=1), 5.1 s (N=2), 7.2 s (N=3) | Current best-evidenced option. |
| Fargate 4 vCPU / 8 GB | 0.2368 | 173 | NOT TESTED. Same CPU count; RSS per process is 0.7 to 1.0 GB (dev measurement), so memory is not the constraint. Performance expected equal to 4 vCPU / 16 GB (ESTIMATED), saving 15% | Worth including in the next experiment; no separate run needed. |
| EC2 c7i.xlarge (4 vCPU, 8 GB), on-demand | 0.2331 | 170 (plus 0.005/hr IPv4) | NOT TESTED; roughly cost-equal to Fargate 4v/8g, no container-launch convenience, adds patching/ops. Free-plan eligibility of this type UNKNOWN (c7i-flex.large was the eligible one) | No meaningful saving; skip. |
| EC2 c7g.xlarge (Graviton, 4 vCPU) | 0.1887 | 138 | NOT TESTED; needs an arm64 build of whisper.cpp and image; speed unknown | Possible later saving (about 19% vs c7i); needs its own test. |
| EC2 c7i-flex.large (2 vCPU) | 0.1107 | 81 | Same 2 vCPU limit as the Fargate 2 vCPU result | Not recommended. |
| Spot / Savings Plans | n/a | n/a | Not evaluated; Spot interruption conflicts with long live sessions | Out of scope. |

## 4. Cost per audio minute (perfect packing, ESTIMATED from the benchmark)

Per speaker-minute = hourly price / (speakers x 60).

| Config and assumed concurrent speakers | $ per audio minute | 1M audio minutes (100% utilisation) |
|---|---|---|
| 4 vCPU / 16 GB, 3 speakers (throughput limit, poor tails) | 0.00155 | about $1,550 |
| 4 vCPU / 16 GB, 2 speakers (acceptable tails, relaxed) | 0.00233 | about $2,330 |
| 4 vCPU / 16 GB, 1 speaker (strict latency) | 0.00466 | about $4,660 |
| 4 vCPU / 8 GB, 3 speakers (untested) | 0.00132 | about $1,320 |

Real utilisation will be far below 100%. At 10 to 20% average utilisation, multiply by 5 to 10. Audio sent only while someone speaks does not help because billing is per task-hour, not per audio second, and the relay processes silence cheaply but the task still runs.

## 5. Where the money is

1. Idle time (a task that is on but unused).
2. Fixed ALB and IPv4 charges, about $35 per month, which exceed the compute cost of a small task if usage is light.
3. CPU per speaker: partial re-decoding of a growing buffer every 0.5 s drives the per-speaker CPU share. A bigger lever than instance size is probably reducing partial decode cost (not evaluated here, requires code change and approval).

## 6. Optimization options ranked by expected value (none implemented)

1. Run the next experiment on 4 vCPU / 8 GB (saves 15% versus 16 GB) and confirm identical capacity.
2. Two processes on one 4 vCPU task, each with 2 threads (could raise speakers per task if CPU contention is the limiter). NOT TESTED (see NEXT_BENCHMARK_PLAN).
3. Partial-cycle policy (longer cycle, decode only the tail window, skip if speech is unchanged). Changes behaviour; must be re-validated for WER and latency. NOT TESTED.
4. Replace ALB + CloudFront with a single CloudFront-to-task path or an NLB; saves about $20 to $25 per month but needs TLS design. NOT TESTED.
5. Scale-to-zero or on-demand start for staging (start task for sessions, stop after idle). Cold start (image pull, 638 MiB model download, model load) is UNKNOWN but several minutes, so it is only viable for staging.
6. Graviton (arm64) test, later.

## 7. Budget position for future work

Credits $100. Owner limits: experimental spend at most $15, preserve at least $75, keep $10 reserve. A proposed experiment (NEXT_BENCHMARK_PLAN) costs an estimated $0.25 to $1.00, so budget is not the constraint; approval is.
