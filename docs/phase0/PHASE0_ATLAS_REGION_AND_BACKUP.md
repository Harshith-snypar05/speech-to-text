# Phase 0 — MongoDB Atlas region, compute placement, and backup/DR

Status: DRAFT (first committed in `0adae4f`). Read-only investigation. Baseline `reliability-refactor` @ `a46c582`. Date 2026-12-03.

**Owner instruction (2026-12-03): Atlas decisions are deferred.** The current Atlas setup stays unchanged: no tier upgrade or downgrade, no paid backups, no region change, no migration, no database configuration change. The following are marked **Pending — Owner Decision** and nothing in this document may be read as approving them: Atlas tier, backup status, data size, recovery strategy (RPO, RTO, retention), region/compute placement. Sections 5 to 9 are analysis kept for when the owner reopens the topic. Phase 0 work continues without blocking on Atlas.
Nothing in Atlas or AWS was touched, queried, enabled, purchased or migrated. No credentials, connection strings or secrets were read or are quoted here (`.env` and `staging_secrets/` were not opened). No database region migration or backup change is approved by this document: every option below is a recommendation that waits for the owner.

**Update 2026-12-04 (owner-reported in chat, not verified by me).** The owner says the Atlas cluster is on the **Free** tier. Section 5 below was written when the tier was unknown and listed M0 as one possibility; the owner's statement makes M0 the working assumption, still unverified (nothing in Atlas was read). The owner **deferred the Atlas console verification checklist** until the tier is changed and will say when. Until then: backup and restore remain unverified, RPO and RTO remain undecided, and no Atlas change, backup activation, restore test or spend is authorized. A backup that has not been restored successfully is not verified. Exit gate 7 still needs evidence, an owner decision or an owner-signed risk acceptance (D-16, N-14).

## 0. How to read the evidence

| Label | Meaning |
|---|---|
| OWNER | Stated by the owner in the Block B brief. Not independently verified. |
| REPO | Read in tracked repository files in this pass. |
| LIVE | Observed on running infrastructure. **None exists for this document**: the Atlas console and AWS were not accessible (the aws-mcp session is expired; Atlas was never queried). |
| ASSUMPTION | My inference. Marked as such; do not treat as fact. |

## 1. Owner-provided Atlas facts (OWNER, unverified)

| Item | Value |
|---|---|
| MongoDB version | 8.0.39 |
| Cloud provider | AWS |
| Region | Mumbai (`ap-south-1`) |
| Topology | 3-node replica set |
| Backups | Inactive |
| Linked App Services | None |
| MongoDB Search | 1 search index |

Not provided: cluster tier, cluster name, number of databases, which database the Search index belongs to, storage size.

## 2. Where does compute run? (item 1 and 2 of the brief)

**Confirmed backend and relay deployment region: none discoverable. There is no live backend or relay deployment that I can show.**

| Finding | Label | Evidence |
|---|---|---|
| The README and `docs/SCRIPTLIV_BACKEND.md` describe the state as "staging only". The launch path is `python run_staging.py` on a local machine, exposed through a Cloudflare tunnel to localhost | REPO | README, backend doc |
| Staging ASR ran on a Windows laptop (NeMo logs under `benchmarks/results/tail_hold/` show `Lib\site-packages` paths) | REPO | log files |
| The laptop's physical location and network are not in the repo | ABSENT | n/a |
| The AWS account (731694851198) is fixed to `ap-southeast-2` (Sydney) by the managed account type | REPO (audit doc), not re-verified today | `docs/performance/AWS_INFRASTRUCTURE_AUDIT.md`, 2026-11-28 |
| That audit found the production-shaped stack **torn down**; only ECR images, S3, Secrets Manager entries, CloudWatch logs and ECS task definitions remain, about $0.50/month. Benchmark Fargate tasks were short-lived | REPO (audit doc) | same |
| Frontend is on Vercel. No `vercel.json` region pin was found, so the function region is Vercel's default unless set in the dashboard | REPO / UNVERIFIED | grep for `vercel.json` |
| `deploy/` contains Docker Compose and a Caddyfile that are provider-agnostic. No Mumbai or Sydney setting appears in them | REPO | `deploy/` |
| No `ap-south-1` or "Mumbai" string appears in deployment config | REPO (absence) | grep |

Conclusion: today the API and relay run on an unlocated laptop. The "Atlas Mumbai vs AWS Sydney" mismatch is **prospective**: it becomes real only if the owner deploys on the AWS account that is locked to Sydney. I did not assume the AWS inventory reflects a live deployment (it does not).

ASSUMPTION: if the laptop is in India, current staging traffic to Mumbai is domestic and probably fast, and that would flatter any staging latency numbers compared with a Sydney deployment. This is untested.

## 3. How compute talks to Atlas, and what a cross-region split would cost (item 3)

The relay does not only talk to the API. It also opens its **own** direct MongoDB connection.

| Path | What crosses to Mongo | Frequency | On the audio path? | Evidence |
|---|---|---|---|---|
| API `authorize` / `_decide` | `settings`, `subscriptions`, `addons`, `usage_sessions`, ledger reads and a reservation write; several sequential round trips | at connect and at each grant extension | No, but it gates session start | `scriptliv_api/app/usage.py` |
| API `record()` | about 10 sequential Mongo operations per report | every 10 s per live session (`REPORT_EVERY_SECONDS` default 10, `relays_phase7c/core/billing.py`) | No (relay posts to API over HTTP with `urllib.request`) | `usage.py`, `billing.py` |
| Relay `mongo_mirror` (direct, via `pymongo`, when `MONGODB_URI` is set) | per final utterance: owner check (`sessions.find_one`, `users.find_one`), an upsert into `transcript_events`, then a second owner check; per session start and end similar | per final utterance | **No.** A background thread drains a queue of up to 10,000 ops, so a slow cluster cannot delay audio or text | `relays_phase7c/core/mongo_mirror.py` |
| Other API requests (history, settings, share) | normal reads and writes | per user action | No | routers |

So there are two independent Mongo clients: the API (which owns metering) and the relay (which mirrors transcripts). A deployment needs a network path and Atlas IP access for both.

### Cross-region cost

Atlas Mumbai (`ap-south-1`) to AWS Sydney (`ap-southeast-2`) is an inter-region hop. I **do not have a measured latency number and will not invent one**. What can be said from the code:

- Every sequential Mongo operation pays one round trip. `record()` makes roughly 10 per report, so its wall time is about 10 x RTT. At a long RTT this is long but it runs every 10 s and off the audio path, so it affects API handler time and connection-pool use, not transcription latency. A grant extension that needs `authorize` mid-session is the more sensitive case.
- Session start (`authorize`) adds several round trips before the user sees "connected", so connect time grows with RTT.
- The relay mirror is queue-based, so a long RTT lowers its throughput. At the capacity this product targets (about 3 concurrent streams per relay) throughput is not a concern, but a full queue drops writes (`queue full; dropping write`), which loses transcript events silently.
- Data transfer between AWS regions is billed. The volume here is small (text events and tiny documents), so I expect the cost to be minor, but I have not priced it. UNVERIFIED.
- Latency-sensitive user-visible metrics in the spec (first word, partial update) depend on audio and ASR, not on Mongo, so I do not expect this split to move them. This is a code-reading conclusion, not a measurement.

Risk rating (my judgement, to be confirmed by measurement): **medium** for connect time and API responsiveness if compute sits in Sydney; **low** if compute is in India; **unknown** for the laptop.

### Measurement plan (FUTURE OPTION; not scheduled, not approved, nothing run)

1. From the exact host that will run the API and relay, run a read-only `ping` command against the Atlas cluster, 100 samples, and record min / median / p95 / p99. Do not run writes.
2. With the existing metering code, time `authorize` and one `record()` call against staging data from that host (a test user only).
3. Repeat from a second candidate location (for example a Mumbai-region host if the owner chooses one, or a short-lived Sydney Fargate task, which costs a few cents and needs separate approval).
4. Decision rule to agree in advance: for example, a p95 connect time above a threshold the owner sets, or a median RTT above about 50 ms between compute and Atlas, triggers a placement change. The thresholds are for the owner to set; none are claimed here.

## 4. MongoDB Search index (item 4)

**Finding: the repository contains no use of MongoDB Search.** A grep over `*.py`, `*.ts`, `*.tsx`, `*.dart`, `*.md`, `*.yml`, `*.json` finds no `$search`, `createSearchIndex`, `searchIndex`, `mongot` or `vectorSearch`. The index creation in `scriptliv_api/app/db.py` (`ensure_indexes`) and `relays_phase7c/core/mongo_mirror.py` is regular B-tree indexes only. The relay's SQLite file also has no full-text table. The product has no search feature (inventory §2: "search ... ABSENT").

So the owner-reported index was created **outside the repo**, by hand in the Atlas UI or a script not tracked, or it is a leftover from an experiment. Its collection, fields and analyzers are unknown to me.

Why it matters:
Classification: **owner-reported, created outside the repo, contents unknown.** I assert nothing about its behaviour.
- If it indexes transcript text, it would hold derived copies of personal data, so deletion, retention and restore rules would need to cover it. How account deletion and any restore propagate through a Search index has **not been verified**; check Atlas documentation and test on a throw-away cluster before relying on either.
- Its resource and cost impact depends on the tier, which is also unknown.

Owner action: in Atlas, open the cluster → Search tab and note the database, collection, index name, and field mappings; or approve a read-only `$listSearchIndexes` aggregation run by the owner. Then either document it as intended (and write it into ADR-006) or drop it later under a separate approval. I will not drop or alter it.

## 5. Atlas tier and backup options (item 5)

The tier is **not stated** anywhere in the repo or the brief. I infer from Atlas's published behaviour (web search on 2026-12-03; confirm on the pricing page before relying on it):

| Tier | Backups | Matches "backups inactive"? |
|---|---|---|
| M0 (free) | No Cloud Backup is available | Yes, by necessity |
| Flex | Automatic daily snapshots, 8-day retention, cannot be turned off | **No.** A Flex cluster would show backups active. So the cluster is not Flex, if the owner's report is right |
| M10 and above (dedicated) | Cloud Backup is optional and off until enabled; billed on snapshot storage size. Continuous Cloud Backup (point-in-time restore) is a further option billed on oplog plus snapshot size | Yes, if never enabled |

ASSUMPTION: the cluster is M0 or an M10+ with backup off. A 3-node replica set exists on M0 as well (Atlas shared tiers are also three-member replica sets), so the topology does not distinguish them. **The Search index count of 1 is also consistent with M0** (M0 allows a small number of search indexes). Owner to state the tier. Version 8.0.39 does not distinguish it either.

Consequences of each:
- M0 also has limits (storage cap of 512 MB, connection and throughput limits, no dedicated resources, no backups). If the cluster is M0 (the tier is not stated; this is an inference), it is a development tier for a product that stores transcripts, and "is the data safe?" would not be answerable as yes by design. The tier is Pending — Owner Decision input (O-1).
- If M10+, there is a monthly cluster charge already; backup is an add-on.

## 6. Backup and disaster-recovery gaps (item 6)

| # | Gap | Detail | Label |
|---|---|---|---|
| 1 | **Restore capability is unconfirmed** | No active backup configuration is reported (owner states backups are inactive). The existence of previously retained snapshots has not been independently verified: nobody has looked at the Atlas snapshot list. Restore capability remains unconfirmed until the snapshot inventory and restore capability are verified | OWNER; snapshot inventory UNVERIFIED |
| 2 | **RPO is undefined** | With no active backup schedule reported, no recovery point is guaranteed. The actual figure depends on what, if anything, exists in Atlas, which is unverified | derived |
| 3 | **RTO is undefined and untested** | No restore procedure has been written or rehearsed in the repo or the runbook | REPO (absence) |
| 4 | The 3-node replica set protects against node failure only | It replicates deletes and corrupt writes too. It is **not** a backup. It also does not protect against region loss | standard behaviour |
| 5 | The runbook target is not met | `docs/PRODUCTION_RUNBOOK.md` §7 sets point-in-time recovery for at least 7 days and a tested restore as the production target | REPO |
| 6 | No retention policy exists for backups | Deletion rights (`DELETE /v1/me`, `/delete-data`) interact with backup retention: deleted data would live on in snapshots until they expire. The privacy policy must say so, and the retention window must be chosen deliberately. `[LEGAL]` | derived |
| 7 | Only a `scriptliv_staging` database is evidenced | There is no separate production database or cluster in the repo. Treat the existing data as staging unless the owner says otherwise (the relay's default `MONGODB_DB` is `scriptliv`, the API's is `scriptliv_staging`: confirm which databases exist and that they are not accidentally split) | REPO |
| 8 | Region loss / DR | One region, no cross-region replica or snapshot copy. Acceptable for V1 only if the owner accepts the risk in writing | derived |
| 9 | No export alternative exists | The repo contains no `mongodump` script or scheduled logical export | REPO (absence) |
| 10 | Docs contradict the topology | `docs/architecture/ACCOUNT_DELETION.md` and ADR-002 assume no replica set and no multi-document transactions. The owner reports a 3-node replica set, so transactions are technically available (a deletion cascade could use them). Reconcile the docs; do not change code in Phase 0 | REPO + OWNER |
| 11 | Sessions/transcripts in the relay SQLite file are a second, unreplicated copy | The relay's `data/transcripts.db` is local disk; on a laptop or an ephemeral task it is lost with the host. Mongo is a mirror, not the primary | REPO (see gap 13 for the container detail) |
| 12 | **Public backup claim is unsupported** | `scriptliv_web/app/(marketing)/delete-data/page.tsx:53` states "Backups of our database are overwritten on their normal cycle". With backups reported inactive and no retention policy (gap 6), the sentence describes a cycle nobody has configured or verified. Public wording change is `[LEGAL]` and is not made here | REPO + OWNER |
| 13 | **Relay SQLite durability in containers** | `deploy/docker-compose.yml` mounts only `./models:/srv/whisper.cpp/models:ro` for the relay, and `relays_phase7c/Dockerfile` has no `VOLUME`. `transcripts.db` sits under `relays_phase7c/data/` (relative to the code), so it is likely lost when the container is recreated. Read from files; not run, not tested on a deployment. The relay copy is also not covered by account deletion (N-12) and has no owner column | REPO (VERIFIED by file read; not run) |
| 14 | **Backup retention versus deletion, and the Search copy** | Deleted accounts and transcripts would persist in any snapshot until it expires (gap 6). The Search index (created outside the repo, definition unknown) holds a derived copy of transcript text; whether and how it follows deletes is unverified | derived; OWNER |
| 15 | **TTL coverage is minimal** | The only TTL indexes in the repo are `throttle.expires_at` and `email_tokens.expires_dt` (`db.py`). No TTL or pruning exists for `email_deliveries`, `provider_events`, `feedback` or the relay SQLite. Retention decisions are pending (N-12) | REPO |

## 7. Additional backup cost (item 7) — no purchase made

I cannot give a dollar figure without the cluster tier and data size, and I will not enable anything to find out. What is known:

- **M0:** backup is not possible. Getting any backup means upgrading the tier first (a paid change). The upgrade price depends on the tier chosen (Flex or M10). I did not look up a number I could not verify for this account.
- **M10+ Cloud Backup:** billed on snapshot storage, which grows with data size and retention window. Snapshots are incremental, so cost is lower than data size x number of snapshots. Atlas documents a per-GB-month rate for snapshot storage; a figure of about $0.14 per GB-month circulates in older material and **may be stale**, so I treat it as UNVERIFIED. For a data set in the low gigabytes the order of magnitude is cents to a few dollars per month. This is an estimate shape, not a quote.
- **Continuous Cloud Backup (point-in-time):** an additional charge based on oplog storage plus snapshot size; higher than snapshots alone and rises with write rate. Needed to meet the runbook's PITR target.
- **Flex:** snapshots are included in the Flex price (daily, 8 days, fixed). It is the cheapest managed way to get any restore capability, but the owner states the cluster is not Flex, and Flex has throughput and size limits to check.
- **Logical export (no Atlas change, near zero cost):** a scheduled `mongodump` from a machine the owner controls, stored encrypted in S3 (about $0.025 per GB-month in the AWS pricing I recall, UNVERIFIED for this region). It gives an RPO equal to the schedule interval (for example 24 h) and an RTO measured in minutes to hours. It is **not** a replacement for managed backup, and it would copy personal data to another location, so it needs the same retention and deletion rules. I did not write or run any export.
- Budget context: the owner's monthly infrastructure budget is about $30. Any Atlas upgrade has to fit inside that, so the choice is a real trade-off rather than a default.

Cost that I am **not** claiming: no figure in this section is a quote, and none was checked against the Atlas billing page or the account. Owner to confirm on the Atlas pricing page for the actual tier.

## 8. Options and recommendations (none approved, none executed)

### Compute placement vs Atlas region

| Option | Pros | Cons |
|---|---|---|
| A. Keep Atlas in Mumbai, run compute in an India-region provider (outside the locked AWS account) | Same-country RTT for DB; customers likely India-first per `docs/SCRIPTLIV_LAUNCH_INPUTS.md`; matches the Mumbai data | The AWS account is locked to Sydney, so this means another provider (adds a subprocessor, a new billing relationship and ops work); keeping AWS (owner decision) conflicts unless used only for CloudFront/S3 |
| B. Keep Atlas in Mumbai, run compute on AWS Sydney | Reuses the AWS account and existing images; decision to keep AWS stands | Permanent inter-region hop for every DB call; connect time and API latency rise; cross-region transfer billing; data crosses borders (privacy/legal check) |
| C. Move Atlas to Sydney (`ap-southeast-2`) to sit next to AWS compute | Collocated DB and compute | Needs a data migration (a database change; **not approved**); users in India are then farther from both; data residency question for India customers `[LEGAL]` |
| D. Keep the current split, measure first (section 3), decide on numbers | No change, no spend; defers the choice until data exists | Nothing is decided; staging numbers from a laptop may not represent production |

**Recommendation (not a decision, not an instruction):** option D is the least-change choice, to be taken up only if the owner later approves the read-only measurement. If measurement then shows a problem, choose between A and C based on where customers are and whether a non-AWS host is acceptable. Do not start a migration before the backup gap (section 6) is closed, because migrating without a restorable snapshot has no safety net.

### Backups (analysis only; deferred, Pending — Owner Decision)

1. **Future option, requires explicit owner approval; not to be executed in Phase 0.** Closing the backup gap would come before the region question. A possible first step: turn on managed backups on the tier the owner chooses, or move to a tier that has them (Flex or M10+)**, after the owner confirms the tier and approves the cost. Needs owner approval; I did not do it.
2. Future option: define RPO and RTO targets for V1 (suggested for discussion: RPO 24 h, RTO 4 h at V1; PITR of 7 days as the runbook states for production). The owner sets the numbers.
3. Future option: rehearse one restore into a throw-away cluster and time it, then record the result. This is the only way RTO becomes a fact.
4. Future option: write the retention rule next to the deletion policy `[LEGAL]`.
5. Guidance, not an action: until backups exist, treat everything in Atlas as disposable test data, and do not onboard external users whose transcripts the company could not recover.

## 9. Owner decisions needed — all Pending — Owner Decision (deferred by owner 2026-12-03)

| ID | Decision / information | Blocks |
|---|---|---|
| O-1 | Atlas tier (M0, M10+, other) and approximate data size | backup cost and options |
| O-2 | Atlas Search index: which database, collection, fields; keep or drop later | ADR-006, privacy review |
| O-3 | Where will production compute run (laptop location now; future provider and region)? | placement option |
| O-4 | Approve the read-only latency measurement (section 3) and, if wanted, a short-lived Sydney Fargate task | measurement |
| O-5 | Approve enabling managed backups once tier and cost are known; set RPO, RTO and retention | D-16 |
| O-6 | Accept or reject a Phase 0 data location of Mumbai for V1 customers; legal review of cross-border transfer if compute is in Sydney `[LEGAL]` | D-08 |
| O-7 | Confirm which Mongo databases exist (`scriptliv`, `scriptliv_staging`) and that no live customer data sits in them | DR scope |

## 10. What was not done

**Amendment 2026-12-04 (repo read only).** Gaps 12 to 15 were added from reading `deploy/docker-compose.yml`, the relay Dockerfile, `db.py`, `(marketing)/delete-data/page.tsx` and the account-deletion code. Still no Atlas or AWS call, no backup activation, no config change and no spend. The Atlas decisions in §9 stay "Pending — Owner Decision" and Atlas is unchanged. Phase 0 exit gate 7 cannot be met without an owner decision or a documented risk acceptance (D-16, N-14).

No Atlas or AWS API call; no `mongodump`; no `$listSearchIndexes`; no latency test; no pricing quote; no `aws login`. Docker was also down, so no image was built. Every cost and tier statement above is therefore an inference from the owner brief and public documentation, not a reading of the account.
