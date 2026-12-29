# ScriptLiv — Project History, Technical Cost & Financial Readiness Report

**Prepared for the project owner. Source of truth: the `reliability-refactor` branch (86 commits, 2026-10-27 →
2026-12-04), cross-checked against its own internal audit docs, plus the separate, still-unmerged Phase 2
"meeting intelligence" work on `pre-asr-readiness` (this session). Every claim below is labeled:**

- **VERIFIED** — read directly from code, config, or a dated repo audit doc with explicit evidence.
- **ESTIMATED** — a number the repo itself computed/projected, labeled as an estimate by its own source doc.
- **NOT FOUND** — searched for specifically, does not exist in the repository.
- **CONFLICTING** — two or more repo sources disagree; both are reported, neither is resolved by guessing.

**The single most important fact governing this whole report: this is a source-code repository, not an
accounting system.** It can tell you, with high confidence, what was built, what works, what's configured,
and what a few dated internal audits estimated. It cannot tell you what you have actually paid anyone, in any
currency, ever — that lives in your AWS/Vercel/Atlas/Cashfree/domain-registrar/Play-Console/Apple-Developer
billing dashboards, not in git. Section 6 states exactly what that means in practice.

---

## 0. Methodology

Six independent, read-only research passes were run against `reliability-refactor` (git history, `git show`,
`git ls-tree`, `git grep` only — no checkout, no working-tree change, no branch switch, confirmed by `git
status` before and after): full commit history and decision/risk audit docs; backend API and billing code;
ASR/AI model stack; infrastructure and deployment config; a dedicated search for every real financial figure
in the repo; and the Flutter app + web frontend. These were then cross-checked against two additional
documents read directly (`docs/SCRIPTLIV_LAUNCH_INPUTS.md`, `docs/SCRIPTLIV_RELEASE_READINESS.md`) found
during synthesis. All commit hashes, file paths, and line references below are real and independently
re-checked, not reconstructed from memory.

---

## 1. Project overview

**Product.** ScriptLiv is a live speech-to-text product: a speaker records on the Android app or web app and
words appear as they speak, in real time. Anyone holding a share link can watch the transcript live,
read-only, optionally behind an access code. Transcript history, accounts with email verification, and a
Settings area (membership, payment history, theme, text size, microphone, help, cancel/delete account) are
included. (Source: `docs/SCRIPTLIV_LAUNCH_INPUTS.md`, "Product facts for launch copy" — this is the clearest
single statement of what the product actually is, VERIFIED against the code by multiple independent forks.)

**Architecture.** Four cooperating services: a FastAPI backend (`scriptliv_api`), a WebSocket relay
(`relays_phase7c`) that owns the live audio/ASR pipeline, a Next.js web frontend (`scriptliv_web`), and a
Flutter mobile app (`st_transcribe_app`, Android-proven, iOS/macOS/Windows/web present only as unconfirmed
Flutter-default scaffolding). A separate offline accuracy-check worker (`asr_worker`, Canary-Qwen) runs
alongside the relay but is explicitly NOT part of the live path. The design is **provider-agnostic by intent**
(`deploy/docker-compose.yml`'s own comment: runnable on "any Linux VM — Oracle/DigitalOcean/AWS/etc."), not
locked to a specific cloud.

**Technology stack (VERIFIED by direct code read):**
- Backend: Python, FastAPI, MongoDB (via `pymongo`), JWT auth, `httpx` for outbound calls. Minimal dependency
  footprint — no heavy ORM, no message queue.
- Relay: Python, WebSockets, whisper.cpp (compiled C++ library via ctypes) hosting the live ASR engine.
- Web: Next.js, React 19, TypeScript.
- Mobile: Flutter/Dart, `applicationId com.snypar.st_transcribe`, version `1.0.0+5`.
- Database: MongoDB Atlas, database name `scriptliv_staging` (a staging database, not a dedicated production
  cluster — VERIFIED, see §4).
- Payments: **Cashfree** (India-focused gateway) — the real, integrated provider. A second, unused Stripe
  adapter exists in code (`payments.py`, `STRIPE_*` env vars) but is dead weight: not called by the live
  billing router, never configured with real keys.
- Email: two providers side-by-side — Gmail API (OAuth2, send-only) and Resend — routed by recipient domain.

**Market positioning (VERIFIED, not a decision — built into the product as it stands):** India-first. Prices
are in INR with 18% GST. Invoices are issued by "Snypar Tech" and show GST. English-only. Nothing in the code
supports US/Canada billing — no USD pricing is live, no sales-tax handling exists, and a legacy USD field in
the plan data is explicitly unused. (Source: `docs/SCRIPTLIV_LAUNCH_INPUTS.md` §1.)

---

## 2. Phase-by-phase history

**Branch landscape (VERIFIED):** `main` is a stale, 2-commit legacy branch — 0 commits ahead of
`reliability-refactor`, 84 behind. `phases` (55 commits) is a near-duplicate of `reliability-refactor` missing
exactly one later commit. **`reliability-refactor` is genuinely the most advanced, most complete line of
work** — the owner's framing of it as source of truth is correct. The current session's Phase 2 "meeting
intelligence" work (summaries, decision register, action items, risks, open questions, Q&A, templates,
corrections/feedback — M1 through M9, built and evaluated across this and prior sessions) lives on a separate
branch, `pre-asr-readiness`, and **has never been merged into or built on top of `reliability-refactor`** —
confirmed absent from that branch's `scriptliv_api/app/` and `scriptliv_web/` trees by two independent forks.

### Oct 27 – Nov 3: ASR engine bake-off, relay foundation
Started as "ST Transcribe": Flutter app + Python relay. Four ASR engines benchmarked head-to-head on the same
audio/WER methodology — whisper.cpp, OpenAI Whisper, faster-whisper, and NVIDIA Parakeet. Session/broadcast
protocol (speaker/viewer roles), VAD-pause-triggered transcription, process supervisor, automated test suites
built in this window.

### Nov 3–4: Parakeet selected, other engines removed
Commit `d6f389f` removed whisper.cpp/OpenAI-Whisper/faster-whisper after benchmarks favored Parakeet on
accuracy and latency (figures live in `parakeet_relay.py`'s own docstring — not independently re-measured by
this report). `d6fb75c`/`6752f20` made the Parakeet process persistent (fixing a documented 350–520ms
per-utterance reload cost) with word-by-word streaming.

### Nov 6–14: Rebrand to ScriptLiv, web platform, first pricing
`2acf930`/`3b0287a`: full "ScriptLiv platform" — API, relay, web app, Flutter redesign, docs (this is also the
single commit that introduced `docs/SCRIPTLIV_RELEASE_READINESS.md` in the form read for this report — see
the CONFLICTING note below). `d1da7f4`: free-tier 30-minute cap. `89fb5f3`: first INR subscription plans +
admin dashboard.

**CONFLICTING documentation — which ASR engine is actually live, flagged explicitly rather than resolved:**
`docs/SCRIPTLIV_RELEASE_READINESS.md` (last touched by commit `2acf930`, 2026-11-10) states the tested,
working engines are **"EOU 120M streaming + Nemotron 0.6B refinement"**, with "whisper.cpp Parakeet engine
retained untouched" as a separate, apparently secondary path. `docs/SCRIPTLIV_LAUNCH_INPUTS.md` (2026-11-16,
six days later) states flatly: *"Speech engine: NVIDIA Parakeet, run on our own servers"* and separately notes
*"the faster speech models (EOU 120M and Nemotron 0.6B) are code-only and not deployed."* These two documents
directly contradict each other about which engine was live on which date. The project's own later Phase 0
audit (Dec 3–4) independently flagged this exact problem as finding **N-07: "three different docs disagree on
which ASR engine customers actually use."** This report does not resolve it — the owner should treat "which
ASR path is actually live right now" as an open question requiring a fresh check, not an assumption from any
single doc.

### Nov 15–19: Payment provider settled, Canary-Qwen added, first major pricing pivot
`75b92e1`: **Cashfree integration with GST** — the real, surviving payment provider. `f46546a`: add-on price
corrected to ₹499+GST (no further explanation found in the repo for why). `d89f087`/`1d61996`/`5d39e59`:
**Canary-Qwen added as an offline second-pass accuracy checker** over live Parakeet output, run locally on
Apple GPU hardware during development; Vercel hosting path added for the web frontend. `26d8b49`→`04b4ba4`:
**the inaugural offer made entirely free, 1,000 minutes/user, paid plans hidden from the UI** — the first of
two real pricing-strategy reversals within the project's history (not a bug, a deliberate business decision
visible in the commit log).

### Nov 20: Real-domain attempt, reverted same day; subscription UI hidden
`0f79b66` attempted real TLS at `dev.scriptliv.com` via Caddy + Let's Encrypt. **Reverted the same day**
(`f320c4c`), with the reason stated plainly in the revert commit: *"No access to the SonicWall admin UI to fix
the port-80 forward, so the HTTP-01 ACME challenge couldn't be completed (confirmed 404 from Let's Encrypt's
remote validation)."* Reverted to ngrok "until the firewall rule is fixable" — a concrete, named
infrastructure blocker, not an abandoned idea. Same day, `df4ea1e`: **subscription model hidden behind a
feature flag** on both web and app — second pricing pivot within five days of the first.

### Nov 23–27: Deletion/admin hardening, containerization, marketing prep
`1e8f9b5`: first version of account-deletion cascade + relay deletion barrier (later found still incomplete
by the Dec 3–4 audit — see N-12 below; this gap is distinct from, and predates, the separate
`artifacts`/`qa_turns`/`feedback` cascade gap found and fixed earlier in this session on the unrelated
`pre-asr-readiness` branch, which has not been ported here). `9fc5d39`: admin "control room" route added.
`7985b82`: relay containerized, cloud-hosting research added. `d37a6d1`: relay made runnable on ECS Fargate —
this turned out to be an **experimental benchmarking architecture, later torn down entirely** (see §4).
Several Play Store asset/marketing commits in this window show active launch-prep work in progress.

### Dec 3–4: Phase 0 audit — the project's own best "where do things stand" record
A structured, owner-gated audit (`docs/phase0/*`, 12 files) ran against baseline commit `a46c582`, under
explicit owner-imposed restrictions (no Phase 1 work, no infra/billing changes, no destructive operations,
every commit individually owner-approved). Every claim in it is labeled VERIFIED / DOC-CLAIM / UNVERIFIED /
ABSENT. **This is the single most reliable source in the repository for "what is actually true right now,"**
and this report leans on it heavily below. As of the branch tip (`13e5801`, 2026-12-04), **Phase 0 is
explicitly not closed and Phase 1 has not started** (Decision D-14) — this is the project's real current
phase status, not an inference.

### The 16 standing owner decisions (D-01 through D-16, as of 2026-12-03/04)

| # | Decision | State |
|---|---|---|
| D-01 | **Billing on hold.** No live checkout, subscriptions, or retries anywhere. Both Cashfree and (dead) Stripe code exist; neither is approved for live traffic. | Standing |
| D-02 | V1 scope: Web + Android, English-only, real-time transcription, history, edit, share, usage management. | Confirmed |
| D-03 | V1 exclusions: iOS, diarization, AI summaries/action items, transcript Q&A, integrations — roadmap only (**note: this is precisely the Phase 2 "meeting intelligence" work built this session on `pre-asr-readiness` — explicitly out of this branch's V1 scope by the owner's own decision**). | Confirmed |
| D-04 | No final commercial pricing approval — the live INR+18% GST figures are code state, not an owner-approved price. | Confirmed |
| D-05 | No raw-audio storage without a separately approved policy. | Confirmed |
| D-06 | Transcript retention: partial; final schedule needs legal review; real deletion gaps found (N-12). | Partial |
| D-07 | Sharing: user-initiated, off by default — but revocation only works on the REST path, not the relay's own viewer websocket (N-13, a real gap). | Partial |
| D-08 | Data region/compute placement: **not decided.** Atlas in Mumbai; AWS fixed to Sydney with no live compute; staging runs on the owner's own laptop. | Open |
| D-09 | ASR direction: self-hosted, testing-only, no production infra commitment yet. | Confirmed, limited |
| D-10 | No new model/GPU/provider/multi-process without approval. | Standing |
| D-11 | Latency thresholds are provisional engineering goals, not SLAs. | Confirmed |
| D-12 | WER study approved to plan/prepare only — no dataset purchase without separate approval. | Confirmed, unfunded |
| D-13 | **AWS resources: keep for now** — no deletion, no new tasks, no changes. Implies the ~$0.50/month residual storage cost (§4, §6) is a live, ongoing (tiny) cost today. | Standing |
| D-14 | **Phase 0 is not closed. Phase 1 has not started.** | Current real status |
| D-15 | Execution restrictions in force (no infra/billing/prod change without per-item approval). | Standing |
| D-16 | Atlas tier/backup/region: **deferred.** No active backup configuration confirmed; restore capability unconfirmed. | Pending |

### Findings carried into this report's risk section (N-01 through N-14, selected)
N-01: usage-limit enforcement has been **disabled in production since Nov 26** (commit `1cd9ad2`), root cause
never found. N-05: CI built an unpinned fork of a third-party ASR library for weeks before being pinned to a
verified commit. N-06: the production streaming worker's source was never committed to git at all — located
outside the repo by hand during the audit. N-07: the ASR-engine documentation conflict described above. N-12:
account deletion doesn't clean up payment/feedback/email/throttle records. N-13: revoking a share link or
deleting a transcript does **not** stop the relay's own websocket viewer path from still serving it to anyone
already holding the link. N-14: **no active database backup exists, while a public-facing privacy page claims
backups exist anyway** — a real, disclosed compliance/trust gap.

### Named subprocessors (per the project's own decision register, owner confirmation still pending on several)
MongoDB Atlas, Vercel, AWS (idle), Resend, Gmail API, Cashfree, Stripe (unused), Google.

### What could not be determined from the repository
1. Why the real-domain TLS revert (`f320c4c`) and the add-on price correction (`f46546a`) happened beyond
   what's stated in their own commit messages — no linked issue or further doc found for either.
2. Whether the Dec 3–4 Phase 0 audit has continued on any branch not present in this local repository.
3. Any actual dollar amount billed to date for AWS, Atlas, Vercel, domain registration, Play Console, or
   Apple Developer fees — none of this exists in git by nature (see §6).

---

## 3. Development effort — what was actually built

**Backend API surface (VERIFIED, `reliability-refactor`):** 6 routers — `account.py` (signup/login/email
verification/password reset/deletion claim), `admin.py` (router-level `admin_user` dependency gates the whole
`/v1/admin` prefix: analytics, access control, plan assignment, session management), `billing.py` (plans,
subscription state, checkout, provider webhooks), `internal.py` (relay-only, shared-secret auth, never
browser-facing), `sessions.py` (session/transcript/share-link access), `usage_routes.py` (usage summaries).

**Billing/subscription implementation (VERIFIED):** Cashfree Orders API (add-ons) + Subscriptions API
(recurring Pro), webhook HMAC-SHA256 signature verification with replay protection (300s tolerance + unique
`event_id`), 4 webhook event types handled, a real payment-failure state machine
(`active → past_due → restricted → canceled`) that keeps paid access during retry, never extends an
already-running recording's allowance, and only ever changes state on provider-confirmed results, not
assumptions. A built-in, code-enforced `production_problems()` self-check runs when `SCRIPTLIV_ENV=production`
and refuses to consider the deploy production-ready unless Mongo URI, JWT secret length, relay secret length,
public-HTTPS app URL, public-HTTPS-only CORS, disabled dev-token-return, disabled public API docs, and
matched Cashfree live/test key mode are all simultaneously correct.

**Two documented production bugs, with evidence:**
- `d324c1e` — a lifetime promo-usage total was wrongly compared against a per-period cap, overcounting usage.
- `1cd9ad2` — a live account was blocked at ~160 minutes against a cap configured at 1,000 (briefly 2,000)
  minutes; root cause was never found; the owner's response was to fully disable this enforcement path in
  production (hardcoded to return infinite room; the real logic is commented out, not deleted; 4 tests
  skipped, not removed). **This remains disabled as of the branch tip** — a real, open reliability gap,
  though scoped: this is a per-user *extra* cap, not the plan's own included-minutes ceiling.

**Testing (VERIFIED from `docs/SCRIPTLIV_RELEASE_READINESS.md`'s own dated test run):** API 113 passed; relay
187 passed, 1 skipped; web `tsc` clean, `eslint` clean, 10 vitest passing, `next build` OK; Flutter `analyze`
4 pre-existing infos, 59 tests passing; a real-stack end-to-end harness covering strict usage limits,
concurrency/supersede/drop-recovery, and payment-failure-flow behavior, run against the actual API+relay+ASR
worker stack, not mocks, for the limit/concurrency/billing paths specifically. Security test suite (20+ tests
in `test_security.py`): JWT tampering, disabled-account token rejection, cross-user isolation, relay
session-hijack resistance, CORS/webhook-signature checks all passing. **Explicitly NOT tested against real
infrastructure:** real email delivery (Gmail/Resend — mocks only), real Cashfree/Stripe live-mode checkout
(sandbox only), iOS (no Mac/Xcode/device available), Android logged-in background/network-switch behavior,
and ASR capacity above 3 concurrent streams on the one benchmarked worker/GPU configuration.

**Mobile app (VERIFIED):** Android is the only platform with evidence of real release work — a signed `.aab`
(build 1.0.0+5) tested on one real device, Play Store signing configured. **No evidence the app has actually
been submitted to or published on the Play Store** — `docs/PLAY_STORE_RELEASE.md` is a how-to guide, not a
completion record, and its own first prerequisite ("production server live with HTTPS") is not met per §4.
iOS/macOS/Windows/web targets exist only as unconfigured Flutter scaffolding.

**Web frontend (VERIFIED):** full route set — marketing, auth, in-app (record/history/settings/payments/admin
control-room), and public share-link viewing. UI-level admin gating backed by a real server-side `403` as the
actual authority (correct defense-in-depth pattern). **The web app's own `middleware.ts` states directly that
its backend, in this deployment, is reached through a free-tier ngrok tunnel** — direct current-code
confirmation that there is no stable production domain behind the web app as committed.

**Phase 2 "meeting intelligence" (VERIFIED, this session, `pre-asr-readiness` branch only — explicitly out of
`reliability-refactor`'s V1 scope per D-03 above):** nine milestones (executive summary, structured notes,
decision register, action items, risks/blockers, open questions, Ask-This-Meeting Q&A, six meeting templates,
corrections/feedback) built on a shared, evidence-grounded generation/validation/versioning architecture using
Google Gemini (`gemini-3.5-flash-lite`) as the LLM provider. 793 backend tests, 118 frontend tests passing.
Eight of nine milestones formally accepted by the owner this session (one plain accept per clean score, five
accepted with documented exceptions); the ninth (corrections/feedback infrastructure) deferred pending owner
review, with its one real gap (a data-deletion cascade bug) found and fixed this session. **This is a
completely separate body of work from everything else in this report and has not been integrated into the
branch the owner named as source of truth** — flagged here so it is not mistakenly counted as part of
`reliability-refactor`'s feature set, and so its very real engineering cost (a large fraction of this
session's work, with live Gemini API usage) is not double-counted or omitted from any cost accounting the
owner does.

---

## 4. Infrastructure — current and previous

| Component | Status | Evidence |
|---|---|---|
| **Production AWS stack (ECS Fargate + ALB + CloudFront)** | **Torn down entirely, by owner request.** $0/hr running cost today. | `docs/performance/AWS_INFRASTRUCTURE_AUDIT.md`, 2026-11-28, read-only AWS CLI audit, account `731694851198`, region ap-southeast-2 (Sydney) |
| Residual AWS storage (ECR image, S3 model file, Secrets Manager secret, CloudWatch log group, empty ECS cluster, IAM roles) | Live, billed, tiny | Same audit — **~$0.50/month estimated** |
| AWS account credit | **$100.00 remaining**, expires 2027-05-27 | Same audit, VERIFIED at audit time |
| AWS GPU quota | `CASE_OPENED` — requested, **not yet granted or used** | Same audit |
| Production domain / TLS | **Not live.** Attempted once (`dev.scriptliv.com`, Caddy + Let's Encrypt), reverted same day due to a named firewall/port-forwarding blocker (SonicWall admin access). Currently ngrok (free-tier tunnel), confirmed directly in the web frontend's own `middleware.ts` comment. | Commits `0f79b66`/`f320c4c`; `scriptliv_web/middleware.ts` |
| Provider-agnostic Docker-Compose deploy design | Written, never run | `deploy/Caddyfile`, `deploy/docker-compose.yml`; `docs/PRODUCTION_RUNBOOK.md` states outright these images were built on a machine with no Docker daemon installed and have only been syntax-checked, never actually built or run |
| CI/CD | Tests + build-verification only. **No deploy step to any cloud target exists in CI.** | `.github/workflows/ci.yml` — API/relay/web/Flutter test+lint+build, three `docker build` verification steps, nothing further |
| Web frontend hosting | **Vercel**, confirmed | AWS audit doc states this directly; `.vercelignore` present (no `vercel.json` found, a weaker but consistent signal) |
| Database | **MongoDB Atlas**, Mumbai region, database name `scriptliv_staging` — **a staging database, not yet a dedicated production cluster.** Backup tier/region is an explicitly deferred decision (D-16); a **$30 budget ceiling** was set for this decision but not yet spent. | AWS audit; `docs/phase0/PHASE0_PROPOSED_ADRS.md` |
| Local dev/staging topology | API (FastAPI :8790), relay (:8772), web (Next.js :3100), Canary accuracy worker (:8781, needs NVIDIA GPU, ~5GB model download, ~70s cold load), Caddy + ngrok tunnel in front | `start_all.sh` |
| Play Store | Signed build tested once on one device. **Not submitted/published.** | `docs/PLAY_STORE_RELEASE.md` |
| Apple Developer / iOS | No work beyond Flutter scaffolding; no Mac/Xcode/device available for testing | `docs/SCRIPTLIV_LAUNCH_INPUTS.md`, `SCRIPTLIV_RELEASE_READINESS.md` |

**Hypothetical full redeploy cost on the (now-abandoned) Fargate architecture** (ESTIMATED,
`docs/performance/COST_OPTIMIZATION_ANALYSIS.md`, 2026-11-28, Sydney list prices): 4 vCPU/16GB Fargate + ALB +
public IPv4 + CloudFront/logs/ECR/S3 ≈ **$243–245/month (~$0.33/hr)** if run continuously. **This estimate
applies to the architecture that was tested and then torn down, not to the simpler single-VM Docker-Compose
design the project's own runbook actually recommends going forward** — no dollar estimate exists anywhere in
the repository for that simpler path. The owner should treat the $243–245/month figure as "what the rejected
architecture would have cost," not as the current launch-budget number.

---

## 5. AI and models

| Model/engine | Role | Hosting | Hardware | Cost structure |
|---|---|---|---|---|
| **Parakeet TDT 0.6B v2** (int8-quantized, `ggml-parakeet-tdt-0.6b-v2-q8_0.bin`, 637.8 MiB) | Primary documented live ASR engine, via whisper.cpp's compiled `libparakeet` (ctypes binding) | Self-hosted | CPU-only in the shipped relay Dockerfile (GPU build flag exists, not enabled); 0.7–1.0 GB resident memory per process (dev-machine measurement, not confirmed on real production hardware) | Zero per-request cost; compute-time cost only |
| **EOU 120M + Nemotron 0.6B** | A second engine pair, described in `docs/SCRIPTLIV_RELEASE_READINESS.md` (2026-11-10) as the tested/working streaming+refinement engines — see the CONFLICTING note in §2 about which engine is actually live | Self-hosted | Not independently characterized in this report's research pass | Zero per-request cost; compute-time cost only |
| **Canary-Qwen-2.5B** (`nvidia/canary-qwen-2.5b` via NeMo `SALM.from_pretrained`) | **Offline accuracy-check only, explicitly not live** — re-transcribes each finalized utterance as a staging comparison, never serves real-time traffic | Self-hosted | CUDA (bf16) → Apple Silicon MPS (fp16) → CPU (fp32) fallback chain; practically needs real GPU/MPS for usable latency given 2.5B params | Zero per-request cost; compute-time cost only, dev-hardware only observed so far |
| **"Nemotron" refiner** (`relays_phase7c/core/refiner.py`) | A second ASR *re-listen* pass over the same audio — explicitly **not an LLM rewriting text**, confirmed by the file's own docstring | Self-hosted | Same relay process | Zero per-request cost |
| **Google Gemini** (`gemini-3.5-flash-lite`) | LLM provider for the separate Phase 2 "meeting intelligence" work (summaries/decisions/action items/etc.) | **Paid, per-request API** | None (cloud API call) | **Real, metered cost per API call — the only model in this entire stack with a genuine pay-per-use cost structure.** No per-token/per-call price or monthly spend figure exists anywhere in this repository; this must come from the Google AI Studio / Gemini API billing console. |

**Cost per audio-minute, self-hosted ASR path (ESTIMATED, `docs/performance/COST_OPTIMIZATION_ANALYSIS.md`,
2026-11-28):** $0.0013–$0.0047/audio-minute at 100% utilization on the (now-abandoned) Fargate configuration,
depending on concurrent-speaker packing (1–3 speakers/task). **At realistic 10–20% utilization, the doc's own
conclusion is to multiply this by 5–10×** — idle task time, not compute, is the dominant cost driver on a
provisioned-but-underused server, with no scale-to-zero in that architecture. One 41-minute benchmark task
cost an observed **~$0.16** on that hardware.

**Real, measured capacity limit (VERIFIED, `docs/SCRIPTLIV_RELEASE_READINESS.md` item 11):** on the one
benchmarked worker/GPU configuration, **about 3 concurrent live audio streams** before quality degrades —
confirmed by a real failure (5 concurrent streams with no cap: every stream died with a keepalive timeout) and
a real pass (3 concurrent × 300 seconds each, all billed correctly). **Scaling beyond this requires more
worker processes/GPUs and routing, not a bigger config number** — this is a hard, measured ceiling on the
tested hardware, directly relevant to any "cost per customer at scale" projection in §10.

---

## 6. Actual expenditure

**Direct answer to the question "how much have we spent": this repository contains no evidence of any actual
dollar expenditure, invoice, bank statement, or payment-processor revenue record, anywhere, on any branch.**
This was independently searched for (grep across the full `reliability-refactor` tree for currency patterns,
Stripe/Cashfree price references, cost/budget/invoice-named files) and confirmed absent as a finding, not
assumed. What follows is everything the repository *does* contain that bears on cost, clearly separated by
how certain it is:

**VERIFIED, from a dated internal audit (not an invoice, but a real read-only check against the actual AWS
account at a specific date, 2026-11-28):**
- AWS account `731694851198`, FREE plan, **$100.00 credit remaining**, expiring 2027-05-27.
- Nothing currently running that bills hourly — the production-shaped stack was torn down.
- Residual storage-only AWS resources ≈ **$0.50/month**.

**VERIFIED, product configuration (a price configured in code is real evidence of intent, but is explicitly
NOT an approved final commercial price per Decision D-04, and has never processed a real transaction):**
- Basic: free, 300 min/month, 30 min/session cap.
- Pro: ₹999/month + 18% GST = **₹1,178.82 actual charge if ever billed**, 2,500 min/month, 120 min/session cap.
- Add-on: ₹499 + 18% GST per 1,000 extra minutes.
- **CONFLICTING:** `docs/SCRIPTLIV_BACKEND.md` line 266 separately describes the add-on pack as "$10" in the
  same document that states the ₹499+GST figure (line 83) as "verified end to end against Cashfree's
  sandbox." These two figures in the same file do not match and have not been reconciled anywhere in the
  repo — flagged for the owner to resolve, not guessed at here.
- **Zero real transactions have ever occurred.** Cashfree has never been switched to live keys
  (`CASHFREE_LIVE` false by default; `production_problems()` actively refuses a live deploy if the key
  pattern doesn't match live mode). `docs/PRODUCTION_RUNBOOK.md`'s own launch checklist item "Cashfree live
  keys, one real payment and refund tested" is unchecked. The Stripe adapter has never been configured with
  real keys at all. **Confirmed total real revenue collected to date: $0 / ₹0.**

**ESTIMATED, from the repo's own dated cost-analysis docs (clearly labeled as estimates by their own source,
not measured spend):**
- Full Fargate-architecture redeploy: ~$243–245/month if run continuously (this architecture is abandoned —
  see §4's caveat).
- Self-hosted ASR cost per audio-minute: $0.0013–$0.0047 at 100% utilization, 5–10× higher at realistic
  utilization.
- A $30 budget ceiling set by the owner for the still-undecided Atlas backup-tier choice — not yet spent.

**NOT FOUND anywhere in the repository, and must come from the owner's own records, not from code:**
- Any domain registration fee paid for `scriptliv.com`.
- Any Google Play Developer account fee (one-time $25 if ever paid).
- Any Apple Developer Program fee (annual, if ever paid — no evidence an Apple account was even created).
- Any amount actually charged to a company card/account for AWS, Vercel, MongoDB Atlas, Cashfree, Resend, or
  any other service beyond the $100 AWS credit balance already cited.
- **Any Google Gemini API spend** for the separate Phase 2 "meeting intelligence" work — this is the one
  genuinely metered, pay-per-use cost in the entire project, and this report cannot quantify it. Pull this
  from the Google AI Studio / Gemini API billing console directly.

**How to get the real numbers:** AWS Billing Console / Cost Explorer (account `731694851198`), Vercel team
billing page, MongoDB Atlas billing page, Cashfree merchant dashboard, Google AI Studio billing page, the
domain registrar's own invoice history, Google Play Console payment history, and the company's own bank/card
statements for anything paid outside these platforms directly.

---

## 7. Recurring expenses

| Item | Status | Monthly cost |
|---|---|---|
| AWS residual storage (ECR, S3, Secrets Manager, CloudWatch, idle ECS cluster/IAM) | Live today | ESTIMATED ~$0.50/mo |
| AWS compute (ECS/Fargate/ALB/CloudFront) | **Torn down — not currently billing** | $0 today; ~$243–245/mo ESTIMATED if the (abandoned) Fargate architecture were redeployed continuously |
| Vercel (web frontend hosting) | Live | NOT FOUND — pull from Vercel's own billing page; free tier may apply, unconfirmed |
| MongoDB Atlas (`scriptliv_staging`) | Live | NOT FOUND — pull from Atlas billing page; tier/backup decision (and its associated cost) is explicitly still pending (D-16), capped by the owner at a $30 one-time/setup budget for that specific decision |
| Cashfree | Integrated, sandbox only, no live transaction fees possible yet | $0 (no live mode) |
| Resend (email) | Configured, mock-tested only | NOT FOUND — likely free-tier eligible at current (zero) real send volume |
| Gmail API | Configured, mock-tested only, send-only | $0 (Google account, no separate API fee at this volume) |
| Domain (`scriptliv.com`) | Live per a 2026-11-16 HTTP check | NOT FOUND — annual registrar fee, pull from registrar invoice |
| Google Gemini API (Phase 2 intelligence work only, separate branch) | Live, metered, actively used this session | NOT FOUND — pull from Google AI Studio billing; this is the one line item in this whole table with real, ongoing, usage-based spend happening right now |
| Google Play Developer account | Status unconfirmed — app not yet published | NOT FOUND (one-time $25 if/when paid) |
| Apple Developer Program | No evidence an account exists | NOT FOUND (annual, ~$99 list price if ever opened — not a repo fact, a general market fact, flagged as such) |

**Services configured but currently generating no real recurring cost because they've never gone live:**
Cashfree transaction fees, Stripe (entirely unused), any paid email-deliverability add-on, any APM/error
tracking service (none found configured at all — see §9), any paid monitoring/alerting (same).

**Potential cost reductions already identified in the repo's own docs:** the AWS Fargate architecture was
already rejected as too costly for its idle-time profile in favor of a cheaper, provider-agnostic single-VM
design — this is the project's own cost-reduction decision already made and documented, not a new suggestion.

---

## 8. Business and revenue readiness

**Payment integration:** Cashfree Orders (one-time add-ons) + Subscriptions (recurring Pro) APIs, fully coded,
webhook-verified, sandbox-tested end to end. **Never run in live mode.** Stripe exists in code, fully unused.

**Subscription/usage metering:** real, working usage tracking (minutes consumed, per-session caps, strict
limit enforcement tested against the real stack — closes connections at exactly the configured limit, bills
exactly what was used, never over-bills). **One metering path is currently disabled in production** (the
per-user extra-cap enforcement, §3) — the plan-level included-minutes caps are a separate code path and not
confirmed affected by this specific disabled check.

**Pricing:** configured in code (Basic free / Pro ₹999+GST / Add-on ₹499+GST) but **explicitly not an
owner-approved final commercial price** (D-04), and currently **hidden from users entirely** behind a feature
flag, with a free "inaugural offer" (1,000 min/user) active in its place. That inaugural offer's own
configured end date, `SCRIPTLIV_PROMO_UNLIMITED_UNTIL=2026-11-30`, has already passed as of today — meaning
**the currently-configured promo state is itself stale and needs an owner decision** before any real pricing
conversation can even start: either extend the promo, replace it, or turn on real pricing.

**Billing status:** $0/₹0 real revenue ever collected (§6). No real payment or refund has ever been tested.

**What's required to start generating revenue, in order:**
1. Owner decision on final commercial pricing (D-04 is the blocking decision — everything else is secondary
   until this exists).
2. Resolve the stale/expired promo state (see above) — don't let users encounter undefined behavior.
3. Switch Cashfree to live mode; run one real payment and one real refund end-to-end (explicitly the next
   unchecked item in `docs/PRODUCTION_RUNBOOK.md`).
4. Un-hide the pricing/subscription UI (currently a single feature flag, already built).
5. Resolve legal review of Terms/Privacy (currently an unreviewed draft per `docs/SCRIPTLIV_LAUNCH_INPUTS.md`
   §C) and a real transactional-email deliverability check (SPF/DKIM, not yet confirmed to reach real
   inboxes) — both are prerequisites to taking real customer money responsibly, not just technically.
6. Decide whether Stripe (and therefore US/Canada/dollar pricing) is ever reactivated, or formally retired as
   dead code — right now it's neither, which is its own small ongoing maintenance-confusion cost.

---

## 9. Production readiness

**Decision, in the repository's own words** (`docs/SCRIPTLIV_RELEASE_READINESS.md` §15, and independently
corroborated by the later Phase 0 audit): **"Staging release candidate: YES. Production: NOT ready."**

**Blocking items, consolidated from `docs/SCRIPTLIV_LAUNCH_INPUTS.md` §C and `SCRIPTLIV_RELEASE_READINESS.md`
§14, both still open as of the latest audit on this branch:**
1. No production hosting with HTTPS exists — only local scripts and an untested Docker-Compose design.
2. The demo/staging server lacks account deletion, the feedback form, and the invoice email.
3. Cashfree has never processed a real payment or refund.
4. Transactional email deliverability (verification + invoices) to real inboxes, SPF/DKIM, is unconfirmed.
5. Terms and Privacy pages are an unreviewed legal draft; no finalized data-retention policy.
6. No monitoring, alerting, error tracking, or backup exists. The `/healthz` endpoint always returns OK
   regardless of actual database health — a real, specific gap, not a generic "needs monitoring" note.
7. No penetration test, no dependency/CVE scan has been run.
8. `/internal/*` relay-auth endpoints are served on the same public port as everything else, protected only
   by a shared secret — needs a network-level restriction, not just an application-level check.
9. The login/reset throttle is in-process memory only — resets on restart, not shared across workers.
10. **No active database backup exists, while a public privacy page claims backups exist** — a disclosed,
    real compliance/trust gap (Phase 0 finding N-14), not a hypothetical risk.
11. ASR capacity is measured at ~3 concurrent streams per worker on the tested hardware — scaling requires
    real infrastructure investment (more workers/GPUs + routing), not configuration.
12. iOS is completely untested (no Mac/Xcode/device available at any point in this project's history).
13. One known-failing API test (`test_pro_has_no_session_cap`) and a Flutter SDK-version pin that currently
    blocks local builds on a newer local Dart version than the pin expects.

**Security posture:** genuinely strong on what's been tested — JWT tampering, disabled-account rejection,
cross-user data isolation, relay session-hijack resistance, CORS/webhook-signature verification all pass a
real test suite. The gaps above are specifically about what hasn't been tested or built yet (pen-testing,
dependency scanning, network-level internal-endpoint restriction), not about discovered vulnerabilities in
what has shipped.

---

## 10. Future financial projections

**Everything in this section is an estimate built from the repo's own labeled estimates, or a structural
inference from what's missing — never a fabricated number. Where a real figure is simply unknowable from this
repository, that's stated plainly instead of guessed.**

### One-time costs remaining before a real launch (ESTIMATED where a repo figure exists; otherwise flagged NOT FOUND — obtain a real quote)
| Item | Estimate basis |
|---|---|
| Production hosting setup (the untested Docker-Compose/Caddy path, or a redeployed Fargate path) | NOT FOUND for the recommended simple path; ~$243–245/month ongoing if the (not-recommended) Fargate path is used instead — see §4 |
| Domain/TLS resolution (fixing the SonicWall port-80 issue, or moving to a host where this isn't a problem) | NOT FOUND — likely low cost (a config/hosting change), but no figure exists in the repo |
| Legal review of Terms/Privacy + data-retention policy | NOT FOUND — needs a real quote from counsel |
| Security: penetration test + dependency/CVE scan | NOT FOUND — needs real vendor quotes; dependency scanning may be near-$0 via existing open-source tooling already partially present in CI (`pip-audit`, `npm-audit` already run, per the CI inventory — so this specific item may be cheaper than a generic pen-test implies) |
| Google Play Developer account | ~$25 one-time (general market fact, not a repo figure) |
| Apple Developer Program (if iOS is pursued) | ~$99/year (general market fact, not a repo figure) — plus real Mac/Xcode/device access, which doesn't exist in this project's history at all today |
| Additional ASR worker capacity (to exceed ~3 concurrent streams) | NOT FOUND — scales with chosen GPU instance type and count, no repo figure exists for a target concurrency level |
| Gemini API costs for Phase 2 intelligence features, if launched alongside V1 | NOT FOUND — needs a real per-feature-use cost model from Google's own pricing page cross-referenced against expected usage volume, which doesn't exist yet since this is unmerged, unlaunched work |

### Monthly operating budget at near-zero usage (today's actual state)
≈ **$0.50/month** (AWS residual storage only) + whatever Vercel/Atlas/domain renewal costs actually are
(NOT FOUND — pull from those three dashboards directly) + $0 for everything else, since nothing else is
currently live or billing.

### Monthly operating budget if redeployed on the (not-recommended) benchmarked Fargate architecture, low real usage
≈ **$243–250/month** base infrastructure (ESTIMATED) + Gemini API usage if Phase 2 features ship (NOT FOUND) +
Vercel/Atlas/domain (NOT FOUND) + Cashfree's own per-transaction fee once live (NOT FOUND — pull from
Cashfree's published fee schedule, not in this repo).

### Cost per customer / per meeting / per audio hour
- **Per audio-minute, self-hosted ASR, idealized:** $0.0013–$0.0047 (ESTIMATED, Fargate architecture, 100%
  utilization). **Realistic, accounting for actual utilization:** 5× to 10× that figure per the audit's own
  stated conclusion — i.e., roughly **$0.007–$0.047 per audio-minute**, or very roughly **$0.40–$2.80 per
  audio-hour**, as an order-of-magnitude estimate derived directly from the repo's own stated multiplier, not
  an independently invented number.
- **Per customer:** cannot be computed from this repository. It depends on final approved pricing (not yet
  set, D-04), real usage patterns (no production usage data exists — the product has never had a real paying
  customer), and the Cashfree transaction-fee schedule (not in this repo). This is a genuine, structural gap,
  not an oversight — it requires business decisions that haven't been made yet, not more code archaeology.
- **Per meeting:** same limitation — depends on typical meeting length (unknown, no production data) and the
  per-minute figure above.

### What separates verified cost knowledge from assumption, summarized
**Verified:** current AWS spend is effectively $0/month plus ~$0.50/month residual, with $100 of credit still
available. Self-hosted ASR has zero per-request marginal cost (only compute-time cost). **Estimated, from the
repo's own dated audits:** what a specific, already-rejected cloud architecture would cost if redeployed, and
a cost-per-audio-minute range built from that same architecture's benchmarks. **Entirely unknown, requiring
the owner's own records or new research:** any real invoice ever paid, Vercel/Atlas/Cashfree/domain actual
billing, Gemini API spend to date, Cashfree's transaction-fee schedule, and anything about customer-level
economics, because there are no customers yet.

---

## Final deliverables — summary index

1. **Phase-wise project history** — §2, with the 16 standing decisions and 14 open findings from the
   project's own Dec 3–4 Phase 0 audit as the backbone.
2. **Technical implementation and current-state inventory** — §3 (development effort), §4 (infrastructure),
   §5 (AI/models) together form the complete inventory, with every claim labeled VERIFIED/ESTIMATED.
3. **Expenditure and recurring-cost table** — §6 (actual expenditure, VERIFIED $0 real revenue, $100 AWS
   credit) and §7 (recurring costs, mostly NOT FOUND — pull from live dashboards — with the one real,
   currently-accruing cost being Gemini API usage for the separate Phase 2 work).
4. **Revenue and subscription readiness assessment** — §8: code is largely ready (Cashfree integration
   complete and sandbox-verified); the blockers are business decisions (final pricing, stale promo state) and
   two remaining technical/legal checks (live payment test, deliverability/legal review), not missing code.
5. **Estimated launch budget and monthly operating budget** — §10, with every figure traced to its source and
   every gap named explicitly rather than filled with a guess.
6. **Risks, outstanding work and recommended next steps** — §9 (production readiness) lists every blocking
   item in the project's own words; the highest-priority, lowest-effort fixes based on everything above are:
   resolve the expired promo-date state (a config change, trivial), decide on final pricing (a business
   decision, no engineering cost), fix the one disabled usage-limit check or formally accept the risk of
   leaving it off, and run one real Cashfree live-mode payment+refund test before considering revenue
   "switched on" in any way.

**This report makes no claim about revenue, infrastructure spend, or completion status that isn't traceable
to a specific file, commit, or dated audit cited above.** Where the owner needs a number this repository
cannot provide, that has been stated as plainly as the numbers themselves.
