# Phase 0 — AWS resource inventory (from existing audit; not re-verified)

**Evidence age.** Taken from `docs/performance/AWS_INFRASTRUCTURE_AUDIT.md` (2026-11-28, VERIFIED at that time) and `BENCHMARK_RESULTS_TWO_PROCESS.md` (2026-11-28). I did **not** query AWS in this pass: the login session is expired and the owner has said not to assume credentials. Anything below may have changed since. No AWS change was made.
Account: 731694851198, profile `Snypar`, region ap-southeast-2 (Sydney). Plan FREE with $100.00 credits remaining at check time, expiring 2027-05-27. Monthly cost figures are ESTIMATES from `COST_OPTIMIZATION_ANALYSIS.md` (about $0.50/month residual storage). Draft (first committed in `0adae4f`).

| Resource | Purpose | Dependencies | Last-used evidence | Est. monthly | Needed for future benchmarks? |
|---|---|---|---|---|---|
| ECR repo `scriptliv-relay`, image `latest` | Relay container used by benchmark tasks | Task definitions reference it | Benchmark run 2026-11-28 | part of ~$0.50 | Yes (any further Fargate benchmark) |
| S3 bucket: model (637.8 MiB q8 Parakeet) | Model fetched at task start | Task fetch container | Benchmark 2026-11-28 | part of ~$0.50 | Yes |
| S3 `models/bench/` and `models/bench2/` (harness scripts, 4 generated WAVs derived from Svarah clips, `jfk.wav`) | Benchmark inputs | Benchmark tasks | 2026-11-28 | negligible | Yes for repeat runs; WAVs are derived from Svarah, whose licence is recorded as CC BY 4.0 in `benchmarks/dataset_audit/DATASET_COMPATIBILITY_REPORT.md` (attribution required; extra card or gated-access conditions and speaker consent for commercial use are not verified; this is a recorded licence, not legal clearance) |
| Secrets Manager secret `scriptliv/backend` | Backend/relay secrets for deployed stack | Old task defs | Unknown | ~$0.40 per secret (list price; ESTIMATE) | Only if a real stack is redeployed. Contents not reviewed |
| CloudWatch log group `/ecs/scriptliv` (30-day retention, ~88 KB) | Task logs, benchmark ROUND/SUMMARY lines | none | 2026-11-28 | negligible | Holds the only copy of benchmark raw lines until retention expiry. Note: results doc quotes them, raw lines expire after 30 days |
| ECS cluster (empty) | Run benchmark tasks | none | 2026-11-28 | $0 | Yes |
| ECS task definitions (6 ACTIVE revisions incl. `scriptliv-bench2-4v8g:1`) | Benchmark and earlier deployment | ECR image, roles | 2026-11-28 | $0 | Some |
| IAM roles, security groups, subnets | Task execution, networking | ECS | — | $0 | Yes |
| Quota request for G/VT vCPUs | GPU capacity | none | CASE_OPENED, pending at audit time | $0 | Only if GPU path is approved (D-10) |

Not present at audit time (VERIFIED then): running tasks, ALB, CloudFront distributions, NAT, EC2, Elastic IPs, VPC endpoints, autoscaling.
**No live compute in AWS.** The list above is residual storage and definitions only; nothing is running, so this account does not host a live backend or relay. Staging compute is local (owner's laptop plus a Cloudflare tunnel). Do not read this inventory as a deployment.

Outside AWS: frontend on Vercel (region unpinned); database MongoDB Atlas `scriptliv_staging`. Atlas runs on AWS infrastructure but in **Mumbai (`ap-south-1`)**, per the owner (not verified live), and is billed and managed in Atlas, not in this account, so it does not appear in the table. The AWS account is fixed to Sydney, so any future AWS compute here would sit in a different region from Atlas. Backups on the Atlas cluster are inactive (owner). Analysis: `PHASE0_ATLAS_REGION_AND_BACKUP.md`.

## Classification
- **Keep for future benchmarks:** ECR image, model in S3, bench scripts, ECS cluster, roles, newest benchmark task definition.
- **Candidates for later cleanup (not authorised):** older task definition revisions, derived WAVs if licence unclear, secret if no stack is planned.
- **Time-limited:** CloudWatch raw benchmark lines (30-day retention). If raw lines matter for the record, export before expiry; export needs AWS access and approval.

## To refresh this inventory (needs owner action)
Owner runs `! aws login`, then I may run read-only describe/list calls only. Cost Explorer calls cost $0.01 each; I would ask before using them.
