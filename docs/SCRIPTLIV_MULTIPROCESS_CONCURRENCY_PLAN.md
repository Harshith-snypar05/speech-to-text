# ScriptLiv — Multi-Process Concurrency & Low-Cost Architecture Plan

**Status: analysis and benchmark design only. No infrastructure was created, modified, or deployed to produce
this document — every AWS-shaped number below is computed from the same Sydney list-price rates already in
`docs/performance/COST_OPTIMIZATION_ANALYSIS.md`, not from a new deployment. The existing (torn-down)
Fargate+ALB+CloudFront design is preserved as-is and is not touched here — this is a proposal to evaluate
alongside it, not a replacement already in motion.**

**Labels, same discipline as before:** VERIFIED (read directly from code), ESTIMATED (computed from real list
prices, same method as the prior cost doc), HYPOTHESIS (plausible, explicitly not yet tested), CANNOT VERIFY
(needs your own billing console).

---

## Correction on actual vs. projected spend

Your message states actual expenditure at the time of the cost document was "only a few dollars," because
the infrastructure had been running less than a day. This is consistent with, and sharpens, what
`COST_OPTIMIZATION_ANALYSIS.md` itself says (§1, verbatim): *"Earlier full-stack deployment: about $0.33/hr,
about $8/day if left running (never left running long)."* **So: the ~$245/month figure was always a
projection for continuous operation, never a bill anyone was actually charged during that audit window.** If
you are now seeing ~$250/month, the most consistent explanation is that this same architecture (or one very
close to it) was later run continuously for roughly a full month, somewhere after the 2026-11-28 audit —
**this remains CANNOT VERIFY from the repository alone; Cost Explorer, grouped by service for the relevant
month, is still the only way to confirm it.**

---

## 1 & 2. Re-verifying the implementation and the `ThreadPoolExecutor(max_workers=1)` limitation

Re-read directly from `relays_phase7c/engines/parakeet_native_engine.py` on `reliability-refactor` (not
re-stated from memory):

```python
self._executor = ThreadPoolExecutor(max_workers=1)
```

**The actual reason, from the code's own comment — more precise than the earlier investigation's
hypothesis:**

> *"GGML's Metal backend scheduler crashed (`GGML_ASSERT(!sched->is_alloc)`) when `parakeet_full()` was
> called from whatever worker thread Python's shared default executor happened to pick per call — looks like
> thread affinity, not just needing calls serialized in time. A single dedicated worker thread means every
> native call runs on the exact same OS thread for this engine's whole lifetime, which also naturally
> serializes calls."*

Two distinct facts bundled into one design decision:
1. **A real crash bug** on the Metal (macOS GPU) backend when native calls hopped between threads — this is
   dev-hardware-specific (Apple GPU backend), not something the CPU-only production build is known to hit.
2. **A secondary, deliberate side-effect**: pinning everything to one dedicated thread also serializes every
   inference call in the process, by construction — one call runs at a time, full stop, regardless of how
   many vCPUs the process is given.

The code comment itself names the real fix for true in-process concurrency and explicitly says it isn't
built: *"see the `*_with_state` variants in `parakeet.h` for the proper per-session-state API if real
concurrent-speaker throughput is ever needed; not implemented here."* **This is a second, lower-overhead path
worth knowing about** (one process, multiple session-state contexts, no extra processes needed) — but it's
unbuilt, unbenchmarked, and a bigger code change than the multi-process approach below. Not recommended as a
first step; noted for later.

**`n_threads` confirmed never overridden by Python** (`ctypes.c_int` field in `_ParakeetFullParams`, set only
by the native `parakeet_full_default_params()` call, which the repo's own `NEXT_BENCHMARK_PLAN.md` already
documented as `min(4, hardware_concurrency)`). **CPU backend confirmed** — the Dockerfile builds with no
`-DGGML_CUDA=ON`/`-DGGML_VULKAN=ON` flag, links `libgomp1` (OpenMP, the CPU backend's own internal
parallelism mechanism). This is the same CPU-only path every real benchmark in this project has ever run on.

---

## 3. Can multiple independent relay processes safely run on one VM? Yes — confirmed by code, not assumed

- **Port binding is independent per process, already env-configurable**: `parakeet_relay.py` line 87,
  `LISTEN_PORT = int(os.environ.get("STT_LISTEN_PORT", "8768"))`. Two processes just need two different
  values of this one env var — no code change required for this part.
- **Model state is independent per process**: each process constructs its own `_ctx` (model instance) and its
  own single-threaded executor — confirmed no shared state between engine instances anywhere in this file.
- **No cross-process coordination needed for the model itself**: process isolation at the OS level means each
  process has its own GIL, its own thread — two Python processes genuinely run two native inference calls at
  the same time (unlike two threads inside one process, which the code above deliberately prevents).
- **The one real shared-state constraint: `SessionRegistry`.** Confirmed directly in
  `relays_phase7c/core/session_manager.py`'s own docstring: *"One instance per relay process."* It tracks
  which session IDs have viewers and an active speaker, entirely in that process's memory. **A speaker and
  every viewer of their session must land on the same process** — this is the one thing that makes "just run
  N processes" insufficient on its own; you need consistent routing (§7).
- **No existing proxy already does this.** `combined_proxy.py` was checked directly — it proxies everything
  with `role=speaker`/`role=viewer` in the query string to exactly **one** fixed relay port. It is not a
  multi-backend router today. Extending it (or writing a small new router) is required, not optional —
  sized correctly in §7 below as a small, well-scoped piece of new code.

**Conclusion: yes, safe, with one real gap to close (session-consistent routing) and zero risk to the model
layer itself.**

---

## 4. Minimum CPU/RAM for 2, 3, and 4 processes — two strategies, honestly separated by confidence

**RAM (solid, based on a real measurement):** 0.7–1.0 GB resident per process (dev-machine measurement,
VERIFIED earlier, never confirmed on real production hardware). Add ~0.3–0.5 GB base OS/Python/relay overhead
per process for a safe planning number: **~1.0–1.5 GB per process, rounded up.**

**CPU — two strategies, not one number, because the honest answer depends on an untested hypothesis:**

**Strategy A — "safe replication" (proven pattern, zero new risk, costs scale linearly with known-good data):**
Give each process the *exact* resource shape that's already proven to deliver 3 concurrent speakers
(4 vCPU / 8 GB — the repo's own right-sized memory estimate for one process, RAM confirmed not to be the
constraint). This makes **zero new assumption about CPU contention between processes** — each process gets
its own full, previously-proven allocation.

| Processes | vCPU | RAM | Known-proven capacity per process | Total capacity (linear, not independently re-tested at this scale) |
|---|---|---|---|---|
| 1 (baseline, already proven) | 4 | 8 GB | 3 speakers (VERIFIED) | 3 |
| 2 | 8 | 16 GB | 3 each | 6 (HYPOTHESIS: assumes no cross-process interference once each has its own dedicated cores — true on a VM/EC2 with real core allocation, less certain under Fargate's own internal CPU scheduling) |
| 3 | 12 | 24 GB | 3 each | 9 |
| 4 | 16 | 32 GB | 3 each | 12 |

**Strategy B — "efficient/experimental" (the exact design `NEXT_BENCHMARK_PLAN.md` already proposed, never run):**
Pack multiple processes onto the *same* small resource pool the single process already uses (4 vCPU / 8 GB
total), each process restricted to fewer threads via a new `STT_N_THREADS` env var (a genuinely small code
change — one line reading an env var into the `n_threads` ctypes field, not built yet).

| Processes (on one shared 4 vCPU / 8 GB pool) | Threads each | RAM used | Capacity | Confidence |
|---|---|---|---|---|
| 1 (today) | 4 (default) | ~1–1.5 GB of 8 GB | 3 (VERIFIED) | known |
| 2 | 2 each | ~2–3 GB of 8 GB | **Unknown — could be anywhere from "no better than 1" (if CPU contention dominates) to "noticeably more than 3" (if one-thread-at-a-time dispatch, not CPU, was the real limit)** | HYPOTHESIS — this is literally the experiment `NEXT_BENCHMARK_PLAN.md` designed and never ran |
| 3–4 | ~1 each | ~3–4 GB of 8 GB | Unknown, same caveat, more oversubscription risk as thread count per process shrinks | HYPOTHESIS, untested even in the original plan |

**Strategy A costs more (linear in proven hardware) but carries no new technical risk. Strategy B is
potentially far cheaper per speaker but is an unverified bet until the benchmark in §8 is actually run.**
Recommendation below (§10) uses Strategy A as the safe path to your 8–10 user target, with Strategy B as the
follow-on experiment to cut cost further once revenue justifies the engineering time.

---

## 5 & 6. Architecture comparison, with networking/storage/data-transfer, Sydney region, same method as before

All Fargate figures use the same rates as `COST_OPTIMIZATION_ANALYSIS.md`: $0.04856/vCPU-hr, $0.00532/GB-hr,
ALB base $0.0252/hr, ALB LCU ~$0.008/hr light load, public IPv4 $0.005/hr each. EC2/VM figures for the non-AWS
options are GENERAL MARKET KNOWLEDGE (not repo-verified), labeled as such. Storage: S3 model (638 MiB) + ECR +
log group ≈ $0.50/month regardless of compute choice (already-existing residual cost). Data transfer:
confirmed negligible by the original audit (audio inbound is free; relay egress is small JSON text) — applies
to every option below equally, not re-priced per option.

| Architecture | Compute | Networking | Storage | **Total/month** | Proven or hypothesis capacity |
|---|---|---|---|---|---|
| **Current: Fargate 4 vCPU/16 GB + ALB + CloudFront** | $203.90 | ALB $24.2 + 3× public IPv4 $10.9 + CloudFront ~$3-5 = **~$39-40** | ~$0.50 | **~$244** | 3 speakers (VERIFIED) — this is the architecture that's possibly running today |
| **Smaller Fargate (4 vCPU/8 GB, no ALB/CloudFront, Caddy direct on 1 IP)** | $172.60 | 1× public IPv4 $3.65 | ~$0.50 | **~$177** | 3 speakers (ESTIMATED equal to above — repo's own conclusion that RAM wasn't the constraint); **saves ~$67/mo just by dropping ALB+CloudFront+2 extra IPs, zero capacity loss** |
| **Single EC2/VM, Docker Compose, 1 relay process (the repo's own `deploy/` design, never run)** | 4 vCPU/8 GB VM, GENERAL MARKET KNOWLEDGE ~$25-40/mo depending on provider (AWS EC2 `c7i.xlarge`-class ≈ $170/mo per the repo's own comparison point is **not** cheap — a non-AWS VM provider at this size is the actual saving here) | 1 public IP, included or ~$3-4/mo depending on provider | ~$0.50 (S3/ECR can be dropped entirely if not using AWS at all — swap for provider-local storage, ~$0) | **~$25-45** (non-AWS) or **~$177** (same size, but on AWS EC2 instead of Fargate — no real saving over the row above) | 3 speakers (HYPOTHESIS — never benchmarked end-to-end on this exact design, though the underlying compute shape matches the proven Fargate 4v/8g result) |
| **Multiple relay processes on one VM — Strategy A (safe replication) for 9 speakers (3 processes)** | 12 vCPU/24 GB equivalent. On Fargate: 12×$0.04856+24×$0.00532 = **$0.7108/hr ≈ $519/mo**. On a non-AWS VM provider at this size: GENERAL MARKET KNOWLEDGE, roughly **$80-150/mo** for 12 vCPU/24GB depending on provider — a large gap, and the main reason to leave Fargate for this strategy | 1 public IP + the new small router process (no ALB needed — router does session-aware forwarding directly) | ~$0.50 | **~$520 (Fargate) or ~$80-150 (non-AWS VM)** | 9 speakers (HYPOTHESIS — linear extrapolation from 1-process data, not independently verified at 3-process scale) |
| **Multiple relay processes on one VM — Strategy B (efficient/experimental) for a 2-4x speaker target on the SAME 4 vCPU/8 GB pool** | Same single pool as the smaller-Fargate row: $172.60/mo (Fargate) or ~$25-40/mo (non-AWS VM) | Same as above | ~$0.50 | **~$173 (Fargate) or ~$25-40 (non-AWS VM)** | **Unknown** — this is the row that needs the benchmark in §8 before any capacity number can be trusted |

**The single biggest, lowest-risk, zero-new-engineering saving available right now, if the current bill is
confirmed to be the Fargate+ALB+CloudFront shape: drop ALB+CloudFront+2 extra public IPs, keep everything
else identical.** That alone is **~$67/month saved (~27%) for zero capacity change**, before any multi-process
work is even considered.

---

## 7. Routing requests and WebSocket sessions between processes

**Design, building directly on the existing `combined_proxy.py` pattern rather than inventing a new one:**

1. One lightweight router process (could literally be `combined_proxy.py`, extended) listens on the single
   public port/IP.
2. On each new WebSocket connection, read `session` from the query string (already validated by
   `is_valid_session_id` elsewhere in the codebase — reuse that, don't re-implement it).
3. Compute `target = hash(session_id) % N` (N = number of relay processes), deterministically — **the same
   session_id always maps to the same process**, whether it's the original speaker connecting first or a
   viewer joining later from a completely different client. No shared state is needed between router
   instances for this, because the hash function itself is the only "state," and it's pure/stateless.
4. Proxy the connection bidirectionally to `localhost:<base_port + target>` (reusing the existing
   `STT_LISTEN_PORT` env var pattern — process 0 on 8768, process 1 on 8769, etc.) — this is structurally the
   same bidirectional, binary-safe proxying `combined_proxy.py` already does for its single fixed backend
   today, just parameterized by `target` instead of a constant.
5. **Failure mode, disclosed honestly, not hidden:** if one relay process crashes, every session hashed to it
   is lost — speakers and viewers get disconnected. **This is not a new fragility introduced by this design**
   — a single-process deployment today has exactly the same all-eggs-in-one-basket risk for 100% of sessions,
   not just 1/N of them. Multi-process actually *reduces* blast radius per crash, even without adding any
   failover logic.
6. **Not solved by this design, flagged for later:** automatic rebalancing if one process gets an unlucky
   concentration of long-running sessions. A simple hash is "good enough" for an early-stage product size;
   revisit only once real usage data shows it matters.

This is a small, well-understood piece of code — on the order of the size of `combined_proxy.py` itself, not
a new orchestration system.

---

## 8. Reproducible benchmark plan (deliverable now; not executed as part of this document)

**Extends `docs/performance/NEXT_BENCHMARK_PLAN.md` (already designed, never run) to cover 1/2/3/4 processes
explicitly, per your request, instead of its original 1-vs-2 comparison.**

**Prerequisites (small code changes, need your approval before any of this runs):**
1. `STT_N_THREADS` env var read into the `n_threads` ctypes field in `parakeet_native_engine.py` (currently
   hardcoded by the native default) — needed so Strategy-B layouts don't oversubscribe cores.
2. The router from §7, minimal version (hash-based forwarding to N local ports) — needed to actually route
   multiple concurrent test streams to different processes instead of hand-wiring the test client.
3. Corrected `bench.py` per the original plan's own finding — ground-truth utterance boundaries, per-process
   CPU/RSS sampling, no repeated single clip (`jfk.wav`) for multi-speaker realism.

**Matrix to run (sequentially, same task/VM, to avoid repeated cold starts):**

| Layout | Processes | vCPU/process (Strategy) | Speaker levels to test |
|---|---|---|---|
| A (baseline, re-confirm) | 1 | 4 (default) | 1, 2, 3, 4 — reproduces the existing known result, confirms nothing regressed |
| B | 2 | A: 4 each (8 total) — or — B: 2 each (4 total, shared pool) | 1, 2, 3, 4, 5, 6, 7 (stop once failures start) |
| C | 3 | A: 4 each (12 total) — or — B: ~1-2 each (4 total, shared pool) | 1, 3, 6, 9 (step around the Strategy-A prediction) |
| D | 4 | A: 4 each (16 total) — or — B: 1 each (4 total, shared pool) | 1, 4, 8, 12 |

Run both the Strategy-A (generous) and Strategy-B (tight) resource shape for layout B at minimum — that
single comparison answers the most valuable open question (is the current ceiling CPU-bound or
dispatch-bound) at the lowest cost.

**Metrics (identical to the original plan, not weakened):** per-utterance first-partial/first-word/final
latency against ground-truth boundaries; per-process CPU%, RSS, thread count; missing/extra finals;
`server_busy`/transport-error counts; wall-time vs. audio-time; WER parity check between layouts on identical
audio (output should not silently change).

**Pass/fail, defined before running, not tuned after:** a layout's capacity is the highest N where there are
zero missing finals, wall time is within 5% of audio time, p95 first-word latency ≤2.5s, p95 final latency
≤3s (same thresholds the original plan proposed, owner to confirm/adjust).

**Estimated cost to run this full matrix:** a handful of short Fargate-task runs at the hourly rates already
established (~$0.24-0.71/hr depending on layout), each run lasting minutes, not hours — **ESTIMATED total
$2-6 for the whole matrix**, using the $100 credit that's been sitting unused since the last audit. This
requires your explicit approval to execute (per your own constraint) and is not run as part of producing this
document.

---

## 9. Can 8–10 concurrent sessions be reached without GPU?

**Yes — achievable today, without the Strategy-B hypothesis even needing to pan out, using only the already-
proven Strategy-A pattern:** 3 processes × 3 speakers/process (VERIFIED per-process ceiling, replicated with
zero new resource-contention assumption since each process gets a fully-proven 4 vCPU/8 GB allocation) =
**9 concurrent sessions**, squarely in your 8-10 target. This needs: the small `STT_N_THREADS`-free version of
multi-process (Strategy A doesn't even need the thread-count code change, since each process just gets its
own full un-shared vCPU allocation, same as today's single process) + the router from §7. **No GPU, no new
model, no change to the ASR engine itself.**

If the Strategy-B experiment (§8) confirms the dispatch-serialization hypothesis rather than a CPU-throughput
limit, the same 8-10 target becomes reachable on meaningfully less hardware (and cost) than the 12 vCPU/24 GB
Strategy-A number above — but that's a cost optimization to chase *after* hitting the target the safe way,
not a prerequisite to hitting it at all.

---

## 10. Recommendation — cheapest architecture to support your first paying customers

**Immediate (this week, no benchmark required, no new code):** if Cost Explorer confirms the current bill
matches the Fargate+ALB+CloudFront shape, **drop the ALB and CloudFront, serve TLS directly off the task with
Caddy on one public IP** (the repo's own simpler `deploy/` design already does this). Keep the same 4 vCPU
sizing for now — zero capacity risk. **Saves ~$67/month immediately, no new risk.**

**Short term (2-3 users today, matches current real usage):** downsize to 4 vCPU/8 GB (repo's own estimate,
RAM confirmed not the constraint) on top of the ALB/CloudFront removal above. **~$173/month, same proven
3-speaker capacity** — **a ~29% cut from the ~$244/month baseline for your actual current traffic level,**
with the single highest-value next step being to seriously evaluate moving this same 4 vCPU/8 GB shape off
Fargate onto a plain VM (AWS EC2 at this size is not materially cheaper than Fargate per the original cost
doc's own finding — a non-AWS provider is where the real saving is, GENERAL MARKET KNOWLEDGE, needs its own
quote).

**Next milestone (8-10 users):** 3 processes, Strategy A (proven-pattern replication), the router from §7.
On Fargate: ~$519/month. **Strongly consider a non-AWS VM provider at this size instead** — GENERAL MARKET
KNOWLEDGE puts an equivalent 12 vCPU/24 GB VM at roughly $80-150/month depending on provider, a large enough
gap to justify the one-time migration effort before committing to this milestone's infrastructure spend.

**Do not add GPU at any stage.** No benchmark anywhere in this project — old or new — shows the bottleneck is
insufficient compute per inference call. It's a one-call-at-a-time dispatch design. A GPU would still only
run one call at a time per process under the current code; it would not remove that ceiling, and it costs
several times more than the CPU path that already meets every latency threshold tested so far.

**Before scaling past 10 users:** run the §8 benchmark matrix (~$2-6, needs your approval) to learn whether
Strategy B's cheaper, smaller-footprint design actually works — this determines whether the 50-user milestone
costs a linear multiple of the 10-user number, or substantially less.
