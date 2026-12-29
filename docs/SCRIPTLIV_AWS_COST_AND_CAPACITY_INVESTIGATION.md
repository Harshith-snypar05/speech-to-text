# ScriptLiv — AWS Cost & Concurrency Investigation (follow-up to the Financial Readiness Report)

**Labels used throughout, same discipline as the project's own audit docs:**
- **VERIFIED** — read directly from code or a dated repo audit with explicit evidence.
- **ESTIMATED (repo)** — a number the repo's own audit computed from real list prices, labeled an estimate there.
- **GENERAL MARKET KNOWLEDGE** — not from the repo; standard, well-known cloud pricing, stated as such.
- **HYPOTHESIS / NOT TESTED** — a plausible explanation or projection with no benchmark behind it yet.
- **CANNOT VERIFY** — requires access this investigation does not have (your AWS Cost Explorer, billing console).

**Important correction up front, per your own instruction:** this investigation has no access to AWS Cost
Explorer, your billing console, or any invoice. **Your $250+/month figure is owner-reported, not something I
measured.** What I *can* do, and have done below: re-read the two dated 2026-11-28 internal audit docs in
full (verbatim, not paraphrased), check whether anything in git history since that audit looks like a
redeploy, and re-read the actual relay/engine code that determines concurrency. The rest is reasoning from
that evidence, labeled at every step.

---

## 1. Actual AWS cost breakdown

**The repo's last audit (2026-11-28, `docs/performance/AWS_INFRASTRUCTURE_AUDIT.md`) found $0/hr running —
full teardown, by owner request.** VERIFIED (read-only AWS CLI describe/list calls against account
`731694851198`, region ap-southeast-2/Sydney): no ECS services/tasks, no ALB, no CloudFront, no billable
EIP/EC2/NAT. $100.00 of FREE-plan credit remained, untouched. Residual (ECR image, S3 model file, Secrets
Manager secret, CloudWatch log group) ≈ **$0.50/month**, nothing hourly.

**I checked git history between that audit and now for any redeploy — found none.** `git log
reliability-refactor a46c582..HEAD` shows only docs/CI commits (Phase 0 audit writeup, a test-dependency fix,
a CI pin) — nothing that touches `deploy/`, Dockerfiles, or any infra script. **This does not prove nothing
was redeployed** — AWS resources can be created directly via console/CLI with zero git footprint — it only
proves there's no *code change* explaining a redeploy.

**Your $250+/month figure is suspiciously close to one specific number already in the repo: the exact
estimate for the architecture that audit found torn down.** From `docs/performance/COST_OPTIMIZATION_ANALYSIS.md`
(verbatim table, ESTIMATED from real Sydney list prices, not measured spend):

| Component | Hourly | Monthly (730h) |
|---|---|---|
| Fargate 4 vCPU / 16 GB (0.04856/vCPU-hr, 0.00532/GB-hr) | $0.27936 | **$203.90** |
| ALB base | $0.0252 | $18.40 |
| ALB LCU (light WebSocket traffic) | ~$0.008 | ~$5.80 |
| Public IPv4 — 2 on ALB + 1 on task, $0.005 each | $0.015 | $10.90 |
| CloudFront + logs + Secrets Manager + ECR + S3 | small | $3–5 |
| **Total** | **~$0.33/hr** | **~$243–245/month** |

**My reading of your situation: this is very likely either (a) this exact stack, redeployed via the AWS
console or CLI without a corresponding commit, and left running continuously, or (b) something close to it.**
I can't prove which — that's a Cost Explorer question, not a git question.

**Fixed vs. usage-based, from this same breakdown:**
- **Fixed, regardless of traffic:** Fargate task (if always-on), ALB base, public IPv4 charges — together
  **~$233/month even at zero users**, because nothing in this design scales to zero. This is the repo's own
  stated conclusion (§5 of that doc): *"Idle time (a task that is on but unused)"* is listed first as "where
  the money is," and *"Fixed ALB and IPv4 charges, about $35 per month, which exceed the compute cost of a
  small task if usage is light."*
- **Usage-based:** ALB LCU (~$5.80/mo at light load, grows with request volume), data transfer (audio inbound
  is free; outbound text is small — the audit calls this impact "negligible," ESTIMATED).

**Idle resources generating charges right now, per the audit's own residual list:** an ECR repository, an S3
bucket holding the 637.8 MiB Parakeet model + benchmark files, a Secrets Manager secret, a CloudWatch log
group (30-day retention), an empty ECS cluster, IAM roles, and 6 registered-but-unused task definition
revisions. All together ~$0.50/month — **not your $250 problem**, but worth cleaning up regardless.

**To get the real number: AWS Console → Billing → Cost Explorer → group by Service, filter to the current
billing period.** That single screen will tell you definitively whether this is Fargate+ALB+CloudFront (as
above) or something else entirely (a forgotten EC2/GPU instance, NAT Gateway, a data-transfer spike, or a
different account/region than the one audited).

---

## 2. Why only 2–3 concurrent users — and this is the actual root cause, not "needs a bigger box"

**The measured ceiling (VERIFIED, `docs/SCRIPTLIV_RELEASE_READINESS.md`, real-stack test, 4 vCPU Fargate-class
hardware):** 3 concurrent streams × 300s each — pass, billed correctly, no errors. 5 concurrent streams, no
cap — **every stream died with a `1011 keepalive ping timeout`**; the relay's own socket stopped answering
pings because audio backed up faster than it could be processed. The repo's own conclusion, verbatim:
*"Capacity is the real limit: about 3 concurrent live streams per worker on this hardware. Production needs
more worker processes/GPUs and routing, not a bigger cap."*

**The deeper reason, found in `docs/performance/NEXT_BENCHMARK_PLAN.md` (VERIFIED, code-level, dated
2026-11-28) — this is the single most important finding in this whole investigation:**

> *"The audit's most likely bottleneck is serialized inference through one worker thread
> (`ThreadPoolExecutor(max_workers=1)` in `parakeet_native_engine.py`) with partial re-decoding of a growing
> buffer. A thread pool larger than 1 cannot help on one model context; ggml parallelizes inside a single
> call, not across calls."*

**In plain terms: every relay process has exactly ONE inference worker thread, no matter how many vCPUs the
task has.** The extra vCPUs on a 4-vCPU task only speed up *one* inference call at a time (ggml's internal
per-call parallelism, `n_threads = min(4, cores)`) — they do nothing for a *second* concurrent call, which has
to wait in line behind the first. **This is why the measured ceiling is ~3 speakers regardless of box size:
the bottleneck is an architectural one-worker-thread design, not CPU throughput being exhausted.**

**Direct answer to "why does increasing infrastructure cost so much without proportionate concurrency":**
because two of the three things you're paying for (ALB, CloudFront, fixed public IPs — together ~$35-40/mo)
provide **zero concurrency benefit** by design — they're networking/edge services, not compute. And the thing
that *is* compute (the Fargate task) is bottlenecked by a single-threaded dispatcher, so paying for a bigger
task (8 vCPU, 16 vCPU) would very likely **not** proportionally raise the 3-speaker ceiling, because the
limiting factor isn't "not enough CPU" — it's "only one inference call can run at a time in this process,"
which more cores alone doesn't fix.

**Can this be fixed by optimization instead of bigger instances? Very likely yes — but NOT YET PROVEN, and
the repo is explicit about that.** `NEXT_BENCHMARK_PLAN.md` proposes exactly this experiment: run **two
independent Parakeet processes** on the same box (each with its own model instance and a smaller thread
count), instead of one process with four threads. This requires one small code change (an env var to control
per-process thread count, so two processes on 4 vCPUs don't oversubscribe to 8 threads) and was **never run —
no owner approval was given, this plan has sat untested since 2026-11-28.** If it works as hypothesized, it
could raise speakers-per-box without buying more hardware at all; the repo's own pass/fail bar is "layout B
supports at least one more speaker than layout A at the same latency thresholds, or equal speakers at clearly
lower latency." This is the single highest-leverage, lowest-cost thing to actually test before buying
anything bigger.

---

## 3. Review of the previous architecture

**What was deployed, then removed (VERIFIED):** ECS Fargate (one task, one relay process, Parakeet model
pulled from S3 at startup — not baked into the image) behind an Application Load Balancer, with CloudFront in
front for HTTPS/WSS. No autoscaling (`desired count` effectively 1 — and couldn't safely be more than 1
anyway, see below). All of this was **torn down entirely at owner request** before the Nov-28 audit; what
remains is only stored artifacts (ECR image, S3 model, a secret, a log group) costing ~$0.50/month.

**Why Fargate became expensive:** not because Fargate itself is overpriced for what it does, but because the
design has **no scale-to-zero path** — a single always-on task, so you pay 24/7 regardless of whether anyone
is transcribing, plus ~$35-40/month of fixed ALB+CloudFront+IP charges layered on top that exist purely for
HTTPS/routing, not for transcription capacity. The repo's own phrase: *"Idle cost is the dominant issue... cost
per audio minute depends almost entirely on utilisation."* At real-world low/sporadic usage (which is exactly
where an early-stage product is), you're paying for an idle, always-on server most of the time.

**Unnecessary/overprovisioned, per the repo's own analysis:**
- **ALB + CloudFront together**: the repo's own optimization list (§6, item 4) proposes replacing them with a
  single CloudFront-to-task path or a plain Network Load Balancer, estimated to save **$20–25/month**, "but
  needs TLS design" — proposed, never implemented.
- **Autoscaling was never configured, and couldn't safely be turned on without more work anyway**: the
  `SessionRegistry` (who's connected to which session) lives in that one process's memory. Add a second task
  today and viewers could get routed to the wrong process and see nothing — this is a real, disclosed design
  constraint, not a missing checkbox.
- The ALB itself had **no session stickiness configured** — a second finding that would silently break
  multi-task scaling if someone just bumped the task count without also fixing routing.

**Does the current deployment design (what's in `deploy/`) differ from what the cost estimates were based
on?** Yes, and this matters: `deploy/docker-compose.yml`'s own comment describes a **provider-agnostic,
single-VM** design (no ECS, no ALB, no CloudFront — "any Linux VM: Oracle/DigitalOcean/AWS/etc."), explicitly
different from the Fargate+ALB+CloudFront architecture the $243-245/month estimate was built for. **This
simpler design has never been benchmarked or even run** — `docs/PRODUCTION_RUNBOOK.md` states it was written
and syntax-checked on a machine with no Docker daemon installed, nothing more. So: the $243-245/month number
describes an architecture that is simultaneously (a) torn down and (b) not what the repo's own current
deployment design recommends going forward. If your $250 bill reflects the Fargate+ALB+CloudFront shape, it
is not the shape the project's own newer design intends to run.

---

## 4. Cheaper alternatives

**Ground rule applied throughout, per your instruction:** no GPU is recommended unless evidence demands it.
**No GPU benchmark exists anywhere in this repository** — the GPU vCPU quota request was opened and never
granted or used. Every ASR benchmark on record (3 concurrent real-time speakers, passing latency thresholds)
was achieved on **CPU only**. The actual bottleneck identified above (`ThreadPoolExecutor(max_workers=1)`,
one inference call at a time per process) is a **software/concurrency-model** limit, not a raw-FLOPs limit —
a GPU would still only run one call at a time per process under the current design. **GPU is not justified by
any evidence in this project.** INR figures below use an approximate ₹83/USD conversion (my own
approximation for this document, not a verified live rate — recompute with the day's actual rate before
budgeting).

| Option | Monthly cost (USD / INR, approx.) | Concurrent users | CPU/RAM/GPU | Latency/reliability | Ops complexity | Scaling limit |
|---|---|---|---|---|---|---|
| **Fargate 4 vCPU/16GB + ALB + CloudFront** (what was torn down) | $243–245 / ~₹20,200–20,400 — **ESTIMATED (repo)** | ~3 (VERIFIED, single process) | 4 vCPU, 16GB, no GPU | Real-time to N=3; p95 first-word 1.4s(N=1)/5.1s(N=2)/7.2s(N=3) — VERIFIED | Low once set up, but opaque multi-service billing | Needs a session-aware router + multi-task before scaling past 1 task at all |
| **Fargate 4 vCPU/8GB** (same CPU, less RAM) | $173 / ~₹14,350 — ESTIMATED (repo) | ~3, expected equal to 16GB config since RAM (0.7-1.0GB/process) isn't the constraint — **NOT TESTED, repo's own estimate** | 4 vCPU, 8GB | Expected equal to above | Same as above | Same bottleneck (1 worker thread/process) |
| **Single EC2 instance (e.g. `c7i.xlarge`, 4 vCPU/8GB) running the whole app** | ~$170 compute + ~$4/mo public IP / ~₹14,450 — GENERAL MARKET KNOWLEDGE for the instance type, repo-ESTIMATED for the comparison point | Same ~3/process bottleneck applies; no ALB/CloudFront fixed cost removes ~$35-40/mo vs. the Fargate+ALB design | 4 vCPU, 8GB | Similar raw throughput to Fargate at this size (repo: "roughly cost-equal... no meaningful saving" between this and Fargate 4v/8g) | **Higher** — you now own OS patching, container runtime, no managed scaling | Same software bottleneck; adding capacity means adding whole instances, no auto-scale group configured anywhere in this repo |
| **CPU-only VM, right-sized for Parakeet only (e.g. 2 vCPU/4GB, cheap VM provider)** | $10–15/mo range — **GENERAL MARKET KNOWLEDGE** (e.g. DigitalOcean/Hetzner-class 2 vCPU/4GB droplet pricing; not a repo figure) | Likely 1–2 at most, extrapolating down from the 2 vCPU Fargate result, which already "falls behind real time at N=2" (repo, VERIFIED) | 2 vCPU, 4GB, no GPU | Expect worse tail latency than the 4 vCPU result — the 2 vCPU config was explicitly "not recommended" by the repo's own data | Low | Same single-thread bottleneck; smallest box, smallest ceiling |
| **GPU instance for ASR** | $300–700+/mo typical for a small cloud GPU instance — **GENERAL MARKET KNOWLEDGE, not a repo figure** | **Unknown — never benchmarked.** No evidence it would raise the 3-speaker ceiling at all, since the bottleneck is one-worker-thread serialization, not insufficient compute per call | GPU + CPU + RAM | Unverified | Higher (GPU driver/runtime management) | **Not recommended** — no evidence basis, and it's the single most expensive option on this list by a wide margin |
| **Separate API/backend box + separate ASR-worker box(es)** | API/backend: cheap, low-traffic, ~$5-10/mo on a small VM (GENERAL MARKET KNOWLEDGE). ASR worker(s): same per-box cost as the CPU-only VM row above, multiplied by however many you run | Scales roughly with number of ASR-worker boxes × ~3/box, **if** each box runs its own independent relay process — this is the cleanest way to horizontally scale with today's architecture, since each box is naturally an independent process | Per-box as above | Per-box as above; adds a routing layer (which session's audio goes to which worker box) — **not built today**, same SessionRegistry-in-memory constraint applies across boxes, not just across processes on one box | **Medium** — you now need a router/load-balancer that's session-aware, which doesn't exist in any form today | This is actually the most natural scaling path given the current one-process-per-model-instance design, but requires building the session-aware router first |
| **Docker Compose on a single VM** (the repo's own `deploy/` design) | Whole-stack (API+relay+web+Caddy) on one mid-size VM: **$20-40/mo range** for a 4-8 vCPU VM at most cheap providers — GENERAL MARKET KNOWLEDGE. This removes the ~$35-40/mo ALB+CloudFront+multi-IP fixed cost entirely, since Caddy on the one VM handles TLS | Same ~3-speaker ceiling per relay process; this design doesn't change the ASR bottleneck, only removes unnecessary networking overhead | 4-8 vCPU/8-16GB depending on VM chosen | **Never benchmarked end-to-end** — the repo's own runbook says this was only syntax-checked, not run | **Low-medium** — single box is simpler to reason about than 4 AWS services, but you own more of the stack yourself | Vertical only until you add more VMs + a router |
| **On-demand/autoscaled transcription workers** (start a worker per session, stop when idle) | Pay only for actual usage — cheapest in principle | Scales with however many workers you're willing to start concurrently | Per-worker same as CPU-only VM row | Cold start is the problem: image pull + 638MiB model download + model load — **duration UNKNOWN, the repo's own benchmark saw the relay return 502/503 for "several minutes" before being ready, never precisely timed.** The repo itself flags this as "only viable for staging" given that cold-start cost, not production, under the current image design (model not baked in) | **Highest** — needs a real orchestrator (ECS/Fargate-on-demand, Lambda-style cold-start handling, or a VM autoscaler), none of which exists today | Best long-run economics IF cold-start is fixed (bake the model into the image instead of fetching from S3 at startup — not yet done) |
| **Other low-cost hosting (Hetzner, DigitalOcean, Oracle Cloud Free Tier, Lightsail)** | Hetzner/DO: comparable CPU-hour pricing to AWS EC2, often cheaper for equivalent vCPU/RAM, no separate ALB/CloudFront-style fixed overhead for a single-VM design. Oracle Cloud has a genuinely free-forever small ARM tier (4 vCPU/24GB on their Ampere tier, as of general knowledge) that could run the whole staging stack at **$0/month** base compute cost — **GENERAL MARKET KNOWLEDGE, not evaluated or tested against this codebase at all** | Same architectural ceiling as any CPU-only box of similar size | Varies by provider | **Entirely untested against this specific codebase** (ARM whisper.cpp build is mentioned nowhere as attempted; Graviton/ARM was flagged in the repo's own analysis as "possible later saving, needs its own test," never run) | Low for a single VM, same caveats as Docker Compose row | Same: vertical-only until a router is built |

---

## 5. Realistic cost-efficient architecture by milestone

**The one fact that should anchor every stage below: the current per-process ceiling is ~3 concurrent
speakers, and the credible, cheapest path past that is more independent processes, not bigger/GPU boxes —
and that path is designed but unverified (`NEXT_BENCHMARK_PLAN.md`).** Everything below treats that
experiment as a prerequisite, not an assumption.

**Stage 1 — 2–3 concurrent users (now).** This is already within the single-process ceiling that's actually
been measured. **You do not need Fargate+ALB+CloudFront for this.** A single small CPU VM (Docker Compose
design: API + relay + web, or relay separate from a cheap API box) at roughly **4 vCPU/8GB**, no load
balancer, Caddy handling TLS directly on the one box, covers this with headroom removed from the current
~$243-245/mo bill down to roughly the cost of one VM — **GENERAL MARKET KNOWLEDGE range $20-40/month**,
pending your own quote from whichever provider you pick. This alone, if it's what's actually driving your
current bill, could cut it by 80-90%.

**Stage 2 — 10 concurrent users.** Run the `NEXT_BENCHMARK_PLAN.md` experiment first (small code change +
one short, cheap test — the plan's own estimated cost is **$0.25-$1.00**, using the $100 AWS credit that's
still sitting unused). If multi-process parallelism scales as hypothesized, 10 users is plausibly 3-4
independent relay processes across one or two VMs sized ~8 vCPU/16GB each — **HYPOTHESIS, requires the test to
confirm the per-process ceiling actually holds under process-level isolation**, plus building the
session-aware router that doesn't exist today (needed the moment you run more than one process at all, since
`SessionRegistry` is per-process memory).

**Stage 3 — 50 concurrent users.** This is where "separate API/backend box + a pool of ASR-worker boxes"
becomes the right shape (table above) — roughly 15-17 independent relay processes at the current ~3/process
ceiling, spread across however many VMs that implies at your chosen VM size. Needs the router built as a real
service by this point, not a hash-based benchmark trick. Also the point at which it's worth actually running
the Graviton/ARM test (repo-flagged ~19% cheaper per vCPU-hour than the x86 EC2 comparison point, never
tested) and seriously revisiting the partial-decode CPU cost (repo §5, item 3: *"a bigger lever than instance
size is probably reducing partial decode cost"* — a code change, not an infra change, never attempted).

**Stage 4 — 100+ concurrent users.** Now a real orchestrator (autoscaling worker pool, each worker an
independent process/container, started/stopped by demand) stops being optional — this is also the point
where the earlier "cold start" problem (638MiB model fetched from S3 at every start, duration unknown but
"several minutes" observed) must be fixed by baking the model into the image, or autoscaling will be too slow
to react to real demand spikes.

**What to do about MongoDB Atlas and the web frontend at every stage:** neither is implicated in any of the
cost or concurrency findings above. Atlas is a staging-tier database today (D-16 backup/tier decision still
deferred, $30 budget ceiling set, not spent) — right-sizing that is a separate, much smaller decision, not
coupled to the ASR-concurrency problem. Vercel hosting for the web frontend has no evidence of being a cost
driver anywhere in this investigation.

---

## 6. Final recommendation

**Current monthly AWS expenditure:** CANNOT VERIFY from this investigation — your own report is $250+/month;
the last repo-based audit (2026-11-28) found $0/hr running and ~$0.50/mo residual. **Go check AWS Cost
Explorer, grouped by service, today, before anything else** — that single check resolves whether this is the
Fargate+ALB+CloudFront shape (most likely, given how closely $250 matches that architecture's own $243-245
estimate) or something else entirely.

**Minimum viable infrastructure cost for your actual current usage (2-3 users):** a single CPU VM, no load
balancer, no CDN — **GENERAL MARKET KNOWLEDGE range $20-40/month**, not a repo-verified figure, but directly
justified by removing the ~$35-40/mo of ALB+CloudFront+multi-IP fixed cost that provides zero concurrency
benefit at this scale, and the idle-task cost of an always-on Fargate task sized for headroom you aren't
using yet.

**Recommended deployment architecture, in order of what to actually do:**
1. Confirm the real current AWS bill via Cost Explorer (today, costs nothing, resolves the biggest unknown).
2. Tear down whatever is actually running that matches the Fargate+ALB+CloudFront shape, if that's what Cost
   Explorer shows — redeploy on the simpler `deploy/` Docker-Compose single-VM design instead.
3. Run the already-designed, already-cheap (`$0.25-$1.00`) multi-process concurrency experiment
   (`NEXT_BENCHMARK_PLAN.md`) before buying any bigger hardware — this answers the actual question you're
   asking ("can we get more concurrency without bigger boxes") with real data instead of guessing.
4. Build the session-aware router only once you need more than one process at all (Stage 2+).
5. Do not provision a GPU at any stage without a benchmark that specifically shows the single-worker-thread
   bottleneck has been removed and compute throughput, not serialization, is the new limit — no such evidence
   exists today.

**Cost at each milestone (HYPOTHESIS/GENERAL MARKET KNOWLEDGE beyond Stage 1, clearly not repo-verified):**

| Milestone | Infra shape | Estimated monthly cost |
|---|---|---|
| 2-3 users | 1 VM, no LB/CDN | ~$20-40 |
| 10 users | 3-4 processes across 1-2 VMs + a basic router | ~$60-120 (rough multiple of the per-VM cost above; depends entirely on whether the multi-process hypothesis holds) |
| 50 users | ~15-17 processes, real router service, possibly ARM/Graviton for per-vCPU savings | Several hundred dollars — genuinely requires the Stage-2 test results and a real router design before this can be priced honestly |
| 100+ users | Autoscaled worker pool, baked-in model image, cold-start fixed | Scales with actual usage rather than a flat number — cannot be estimated without the earlier stages' real data |

**Estimated cost per audio hour:** using the repo's own per-minute figures (ESTIMATED, 4 vCPU/16GB Fargate,
100% utilization): **$0.08-$0.28/audio-hour** idealized (3-speaker to 1-speaker packing), **realistically
5-10× higher at typical 10-20% utilization — roughly $0.40-$2.80/audio-hour**, consistent with the prior
report. This number is tied to the specific (now possibly-wrong) architecture priced in that audit; it should
be re-derived once Stage 1's actual chosen VM/provider is locked in.

**Which existing AWS resources to retain, downsize, or remove, right now:**
- **Remove nothing blindly before checking Cost Explorer** — you need to know what's actually running first.
- **If the Fargate+ALB+CloudFront stack is confirmed running: tear it down.** It's provisioned for headroom
  (3-speaker ceiling) you're not using today, and ~$35-40/mo of it (ALB+CloudFront+IPs) buys zero concurrency.
- **Retain, as-is:** the $100 credit (use it for the cheap concurrency experiment, not for running a bigger
  box), the S3-stored model file (needed regardless of where you deploy), the ECR image (cheap to keep,
  useful reference).
- **Downsize candidates if you keep any Fargate presence at all:** 16GB→8GB RAM (repo's own estimate, saves
  ~15%, RAM was never the constraint).
- **Clean up regardless of the bigger decision:** the 6 unused task-definition revisions, the empty ECS
  cluster, and confirm the CloudWatch log group retention isn't silently growing — all small, but free to fix.
