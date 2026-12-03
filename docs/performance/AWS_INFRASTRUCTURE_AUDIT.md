# AWS Infrastructure Audit (Phase 1, read-only)

Audit date: 2026-11-28. Scope: AWS account 731694851198, profile `Snypar`, region ap-southeast-2 (Sydney). Method: read-only AWS CLI describe/list calls plus repo reading. No resources were created, changed or deleted by this audit. Spend for this phase: $0.

Evidence labels: VERIFIED (observed directly), PARTIALLY VERIFIED, ESTIMATED (computed from list prices or models), UNKNOWN, NOT TESTED.

## 1. Summary

| Item | State | Label |
|---|---|---|
| Running ECS services / tasks | None | VERIFIED |
| ALB / target groups | None (deleted at owner request) | VERIFIED |
| CloudFront distributions | None (old `dvcz2z4jbmvek.cloudfront.net` is dead) | VERIFIED |
| Public IPv4 / EIP / NAT / EC2 / VPC endpoints | None billable | VERIFIED |
| Autoscaling policies | None | VERIFIED |
| Account plan | FREE, credits $100.00 remaining at check time, expire 2027-05-27 | VERIFIED |
| Quota request for G/VT vCPUs | CASE_OPENED (pending) | VERIFIED |
| Residual stored resources | ECR repo, S3 bucket (model + bench files), Secrets Manager secret, CloudWatch log group, empty ECS cluster, IAM roles, 6 ACTIVE task definition revisions, security groups, subnets | VERIFIED |

Nothing in AWS is running or accruing hourly charges. The residual storage costs roughly $0.50 per month (ESTIMATED).

## 2. Resource classification

| Class | Resources |
|---|---|
| Production | None. The earlier production-shaped stack (ECS Fargate + ALB + CloudFront) was torn down on request. The frontend is on Vercel; the DB is Atlas `scriptliv_staging`. |
| Staging | Same deleted stack was staging-grade (DB is `scriptliv_staging`). Nothing left running. |
| Temporary benchmark | Two Fargate tasks (2 vCPU / 8 GB and 4 vCPU / 16 GB), both stopped. Benchmark task definitions remain registered. S3 objects `models/bench/bench.py`, `models/bench/jfk.wav` remain (kept on purpose, not deleted). |
| Stopped / stored | ECR image `scriptliv-relay:latest`, S3 model (637.8 MiB q8 Parakeet), secret `scriptliv/backend`, log group (30-day retention, about 88 KB). |

The benchmark configuration is not the production configuration. Benchmark tasks ran three containers (`fetch`, `relay`, `bench`), had no billing env, no ALB and no CloudFront, and the load generator shared the task CPU with the relay.

## 3. Compute design (as last deployed)

- Fargate task, one relay process, one Parakeet model instance (q8_0 0.6B TDT), model fetched from S3 into a shared volume at start. The model is not baked into the image (`relays_phase7c/Dockerfile`). Cold start therefore includes pulling the image, downloading about 638 MiB and loading the model. Exact cold-start time: UNKNOWN (the benchmark polling showed 502/503 from the relay for several minutes before `RELAY_UP`, but that was not timed precisely).
- Image: `python:3.13-slim`, `libgomp1`, non-root uid 10002, `RELAY_HOST=0.0.0.0`, port 8772, `CMD python parakeet_relay.py` (no supervisor, no init, no signal handler). PARTIALLY VERIFIED (code read).
- Production sizing considered: 4 vCPU / 16 GB at $0.27936/hr Sydney list price. 2 vCPU / 8 GB is not recommended (see COST doc).
- Autoscaling: none. Desired count was effectively 1. Scale-out is not safe without session-affinity routing because the `SessionRegistry` is in-process memory.

## 4. Networking and data transfer

- ALB in front of the task with no stickiness (VERIFIED earlier in the session). Speaker and viewers of a session must reach the same relay process, so any count above 1 would break viewers unless routing is affinity-aware. Currently moot at 1 task.
- CloudFront in front of the ALB for HTTPS/WSS (deleted).
- Public IPv4 charges: $0.005/hr each (ALB uses 2, a public-IP task uses 1). ESTIMATED about $0.015/hr, about $11/month while the stack exists.
- Data transfer: audio is 16 kHz PCM16, about 32 KB/s per speaker upstream (about 115 MB/hour per speaker). Inbound is free. Outbound is JSON text, small. Cost impact negligible. ESTIMATED.
- WebSocket server uses `websockets.serve(..., max_size=None)`: no frame size limit. Default `websockets` ping (20 s interval, 20 s timeout) applies since not overridden. Per-message deflate defaults to on in the library; whether a client negotiates it is UNKNOWN.

## 5. Health checks, logging, observability

- Relay health: the relay has no HTTP health endpoint of its own in the benchmark build. The earlier ALB health check used the API path (`/sl/healthz`, which returns 503 when the DB is unreachable per `PRODUCTION_RUNBOOK.md`). Relay and API health are different signals. PARTIALLY VERIFIED.
- Logs: CloudWatch log group with 30-day retention. Scheduler JSONL log (`STT_SCHED_LOG_FILE`) and flush diagnostics exist in code but are off by default and were not enabled on AWS. So no queue-wait or inference-time data exists from AWS production-like runs except what the benchmark client measured.
- No CloudWatch alarms, no Container Insights, no dashboards. No synthetic checks. Runbook recommends an external uptime monitor (owner action, not done). VERIFIED / PARTIALLY VERIFIED.

## 6. Storage and model lifecycle

- Model: S3 object (637.8 MiB). Each new task downloads it. Task role has `s3:GetObject` on `models/*` only; no `ListBucket`. This broke `aws s3 cp --recursive` in the first benchmark attempt and is a useful reminder for future task definitions.
- Loading: the model is loaded once per process by `ParakeetNativeEngine` (one `_ctx`). Resident memory 0.7–1.0 GB per process, measured earlier on a dev machine (not on Fargate). No RSS was captured on Fargate. UNKNOWN on Fargate.
- Benchmark artifacts in S3 (`models/bench/*`): left in place, not touched.

## 7. IAM and secrets

- Task execution and task roles exist (kept). Task role is least-privilege for S3 model reads. Secrets in Secrets Manager `scriptliv/backend` (no values read or printed by this audit).
- Managed SCP/RCP apply to this account type (new AWS experience). Region is fixed to ap-southeast-2.

## 8. Findings

1. No running AWS cost: the deployment is fully torn down. VERIFIED.
2. No autoscaling and no redundancy in the design that was deployed. VERIFIED.
3. No relay-level observability on AWS (scheduler log and flush diagnostics were off). VERIFIED.
4. The ALB lacked stickiness, which would silently break multi-task scale-out. VERIFIED (earlier), no longer deployed.
5. Cold start is long (image pull, 638 MiB download, model load). Mitigation options (model on EFS, baked image, warm pool) are not evaluated here. UNKNOWN timing.
6. The relay image runs Python as PID 1 with no SIGTERM handler. On task stop, ECS sends SIGTERM and waits `stopTimeout`, then SIGKILL. In-flight utterances are probably lost and the disconnect-flush path likely does not run. Code-level assumption; NOT TESTED on AWS.

## 9. Unknowns

- Billed cost to date (Cost Explorer API charges $0.01 per call; not queried to keep this phase at $0). Credits still read $100.00, consistent with billing lag or sub-cent usage.
- Fargate RSS, CPU steady state, and `hardware_concurrency` seen by the library (Python `os.cpu_count()` reported 2 and 4 on the two benchmark tasks, which suggests the library sees the task's vCPU count; not confirmed for C++).
- Cold-start duration.
