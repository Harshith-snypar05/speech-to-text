# ScriptLiv Phase 3 — Workflow & Integrations Readiness Audit

**Status: DISCOVERY ONLY. No Phase 3 code exists. This document proposes, it does not implement. Nothing in
this report has been owner-approved.** Read-only audit against the current working tree (`pre-asr-readiness`
branch, where all nine accepted Phase 2 milestones live). No file outside this report was created, modified,
staged, or touched.

**Labels used throughout:** VERIFIED (read directly from this repo's code/config), GENERAL KNOWLEDGE
(publicly documented platform behavior, not verified via a live call — these platforms' own terms can change
and should be re-checked before building), HYPOTHESIS (a judgment call explicitly requiring validation,
not asserted as fact), NOT FOUND (checked for, absent).

---

## 1. Executive summary

ScriptLiv's Phase 2 foundation is real and reusable: a working evidence-grounded artifact pipeline (summaries,
decisions, action items, risks, open questions, Q&A, templates), each claim traceable to a transcript line,
versioned, correctable, with a feedback mailbox already built. **None of Phase 3's connector infrastructure
exists yet** — no OAuth client/token storage, no calendar/meeting-provider adapters, no outbound-integration
code, no webhook receiver for third-party events, no workspace/organization concept at all (today's tenancy
is strictly one user = one account, with no notion of a team sharing a calendar or CRM connection). This is
expected for a Phase 2→3 boundary, not a defect — but it means Phase 3 is a genuine build from a clean slate
on the integration side, landing on top of a solid artifact/provenance layer that does not need to be rebuilt.

The single most consequential finding for planning: **every meeting-platform integration (Zoom, Teams, Meet)
requires a marketplace/app-review relationship with that platform before any customer can use it** — this is
not an engineering task that can be de-risked by writing code first. It gates the calendar/meeting-capture
milestones on a business/compliance timeline this report cannot estimate.

## 2. Current architecture inventory (VERIFIED)

**Services:** `scriptliv_api` (FastAPI backend), `scriptliv_web` (Next.js frontend), plus the ASR relay and
mobile app from the `reliability-refactor` lineage (out of scope for this audit — Phase 3 connector work is
backend/frontend work, not ASR work).

**Auth model (`app/deps.py`):** JWT bearer token (`current_user`), email-verification gate (`verified_user`),
email-based admin allowlist (`admin_user`), a separate shared-secret header scheme for the relay
(`relay_auth`). **No OAuth client-credential or third-party-identity pattern exists anywhere in this
codebase** — every current auth path is first-party (the user authenticating to ScriptLiv itself), never
ScriptLiv authenticating *to* another service on a user's behalf. This is the single biggest net-new auth
surface Phase 3 introduces.

**Tenancy model: single-user, not multi-user.** `grep`ed explicitly for `workspace`/`organization`/`tenant_id`/
`team_id` across `app/` — zero matches. Every collection is scoped by `user_id`/`owner_id` (one person), never
a team or org. **This is a real architectural gap for Phase 3**, not just missing code: a calendar connection,
a CRM connection, or a Slack workspace connection is naturally an organization-level resource in every
competing product — ScriptLiv has no concept to hang that on today. Decide this before writing any connector
code (see §11).

**Database collections (VERIFIED, `app/db.py::ensure_indexes`):** `users`, `throttle`, `subscriptions`,
`usage_sessions`, `addons`, `usage_minutes`, `usage_ledger`, `sessions`, `email_tokens`, `email_deliveries`,
`payments`, `provider_events`, `artifacts`, `qa_turns`, `feedback`. **No `oauth_tokens`, `connectors`,
`calendar_events`, `webhook_events`, or similar collection exists.** Nothing to migrate away from — a clean
design surface.

**API routers (VERIFIED, `app/routers/`):** `account.py` (auth/signup/verification/deletion),
`admin.py` (router-gated by `admin_user`), `billing.py` (Cashfree + dead Stripe adapter — see below),
`intelligence.py` (Phase 2 artifacts, M1-M9), `internal.py` (relay-only), `sessions.py` (session/transcript
CRUD + sharing), `usage_routes.py`. No router for any external integration exists.

**Phase 2 artifact/provenance model (VERIFIED, `app/intelligence.py`) — this is what Phase 3 builds on top
of:**
- `ARTIFACT_TYPES = {"executive_summary", "structured_notes", "decision_register", "action_items",
  "risks_blockers", "open_questions"}` plus the composite `meeting_template:<name>` keys and the separate
  `qa_turns`/`feedback` collections (M7/M9).
- Every claim carries `evidence_seqs` — real transcript line numbers, validated against the actual transcript
  by `_validate_claim`, never trusted blindly from the model. **This is exactly the provenance mechanism
  Phase 3's requirement 9 ("source links and provenance preservation") needs — it already exists for every
  Phase 2 artifact type.** Extending it to "source link into the external system" (e.g. the Jira ticket this
  action item became) is new, but the underlying evidence-linking discipline is proven, not hypothetical.
- `version_compare`, `version_detail`, `to_response` already give any caller a full, auditable history of what
  was generated, corrected, and when — directly reusable for Phase 3's "audit logging" requirement (8) for
  the artifact side; the *execution* side (did the Jira ticket actually get created, when, by what request)
  is net-new and does not exist.
- `submit_feedback` (M9) is a real, working "flag this as wrong/useful" mailbox, scoped by owner+session,
  with no referential-integrity check on the artifact it points to (a known, deliberate, already-accepted M9
  exception) — worth knowing before building an "approve this draft" flow that resembles it structurally.

**External services actually integrated today (VERIFIED, by config variable NAME only — no values read or
reported):** `MONGODB_URI` (MongoDB Atlas), `CASHFREE_APP_ID`/`CASHFREE_SECRET_KEY`/`CASHFREE_LIVE` (payments,
sandbox-only per earlier audits), `STRIPE_SECRET_KEY`/`STRIPE_WEBHOOK_SECRET`/`STRIPE_PRO_PRICE_ID`/
`STRIPE_ADDON_PRICE_ID` (configured but confirmed dead/unused code elsewhere in this project's own history),
`GMAIL_CLIENT_ID`/`GMAIL_CLIENT_SECRET`/`GMAIL_REFRESH_TOKEN`/`GMAIL_SENDER` and `RESEND_API_KEY`/
`RESEND_FROM` (two email providers, routed by recipient domain), `GEMINI_API_KEY`/`GEMINI_MODEL` (the LLM
provider behind every Phase 2 artifact). **No calendar, meeting-platform, Slack, HubSpot, Salesforce, or Jira
credential variable exists anywhere in this config file.**

**Sharing/permissions today (VERIFIED):** a session has an owner and an optional share token/access code;
viewers are read-only. This is a flat, single-resource sharing model — there is no concept of "share this
artifact's Jira export with my team" because there is no team. Relevant context for Phase 3's approval-flow
design (§9), not a defect in itself.

## 3. Phase 3 requirement matrix

| Requirement | Existing implementation | Evidence | Gap | Dependency | Recommendation |
|---|---|---|---|---|---|
| 1. Calendar connection & meeting prep | **Not implemented** | No calendar-related code, config, or collection found anywhere | Full build: OAuth, calendar API client, scope consent, prep-note generation | Needs the tenancy decision (§11) resolved first | Scope as its own milestone (P3.2), don't bundle with capture |
| 2. Meeting-provider adapters (validated first) | **Not implemented** | No Zoom/Teams/Meet code found | Full build, gated on marketplace approval (§4) | Legal/business review of each platform's recording policy, before engineering | Do not start engineering before at least one platform's marketplace path is confirmed viable |
| 3. Verified capture paths (provider API/bot, desktop/browser, upload fallback) | **Partially implemented — upload/transcript ingestion only** | `app/routers/sessions.py`'s transcript-edit path and the relay's own live-capture pipeline (reliability-refactor lineage) already handle "audio/text arrives, becomes a transcript" | No provider-bot or desktop-capture code exists; the *fallback* (user upload) is the only one with real precedent | Provider adapters depend on item 2 | Build/validate the upload fallback's Phase-3-specific framing first — it's the lowest-risk, already-closest-to-existing capability |
| 4. Downstream integrations chosen by evidence, not a catalogue | **Not implemented; no evidence collected yet** | No integration code; no customer-evidence-gathering process found in repo | This is a process gap as much as a code gap — nothing in the repo shows customer discovery happening | None | This audit's §5/§6/§7 is the first pass at that evidence; needs real customer validation next, not more code |
| 5. Map decisions/action items to drafts/records | **Partially implemented — the source data exists, the mapping does not** | `decision_register`/`action_items` artifact types already produce structured, evidenced claims (M3/M4) | No code maps a `decision_register` entry to e.g. a Jira issue payload | Depends on which downstream connector is chosen (§6) | Design the mapper (§9, Artifact-to-Action Mapper) against ONE target system first, not generically |
| 6. Payload preview + explicit approval before execution | **Not implemented** | No preview/approval UI or endpoint exists; M9's `feedback` capture is a *reaction* mailbox, not a *pre-execution approval* gate — structurally related but not the same thing | Full build | Depends on item 5 existing | This is the highest-leverage safety control in the whole Phase 3 scope — do not skip it to ship faster |
| 7. Idempotent execution + audit logging | **Not implemented for external execution; partially precedented for artifacts** | `version_compare`/version history already gives artifact-side audit trail (VERIFIED); nothing records "did we POST this to Jira, and did it succeed" | Needs a new audit-log collection and an idempotency-key design for outbound calls | Depends on item 5/6 | Reuse the `_id`/version-based idempotency pattern already used for artifact versions, don't invent a new scheme |
| 8a. OAuth & permission scopes | **Not implemented** | No OAuth client code anywhere | Full build | Needs a credential-storage design (encrypted at rest — nothing in this repo currently encrypts a stored secret beyond password hashing) | New capability, no existing pattern to extend |
| 8b. Token refresh & revocation | **Not implemented** | Same as above | Full build | Same | Same |
| 8c. Webhooks (inbound, from providers) | **Not implemented** | No webhook *receiver* exists for any external provider. (Note: ScriptLiv's own Cashfree integration *sends* webhook-signature-verified payloads to itself — that's an existing, reusable pattern for signature verification, see `billing.py`'s HMAC check, VERIFIED — but it's not the same direction as receiving Zoom/Slack webhooks) | Full build for inbound; the signature-verification *pattern* is reusable | None blocking | Reuse the existing HMAC-verification code shape from `billing.py`, don't design from scratch |
| 8d. Retries & rate limits | **Not implemented for external calls** | No outbound HTTP retry/backoff wrapper exists in `app/` (the relay has its own backoff logic for AWS-adjacent concerns, unrelated) | Full build | None blocking | Small, generic, build once and reuse across every connector |
| 8e. Pagination | **Not implemented** | No code touches a paginated external API today | Full build, per-connector (every provider paginates differently) | Depends on which connectors are chosen | Don't over-generalize before a second connector exists to prove the abstraction |
| 8f. Connector health monitoring | **Not implemented** | No health-check pattern for anything external exists; `/healthz` itself was flagged in an earlier audit as not even checking the database | Full build | None blocking | Fix the existing `/healthz` gap as part of this work, not a separate task |
| 9. Source links & provenance | **Partially implemented — internal provenance exists, external linking does not** | `evidence_seqs` (VERIFIED) proves the internal half already works | External half (link back to the Jira ticket/Slack message created) is net-new | Depends on item 5 | Extend the existing evidence-seq discipline's *spirit* (always cite the real source) to external links — same principle, new target |
| 10. Minimise copied meeting/message content | **Not addressed** | No policy or code enforces a minimum-necessary-data principle for any future connector | Needs an explicit design decision per connector (what fields actually need to leave ScriptLiv) | Depends on item 5/6 | Decide this per-connector at design time, not as an afterthought — cheaper to decide now than to redact later |

## 4. Meeting-platform feasibility — Zoom, Microsoft Teams, Google Meet

**All three require a marketplace/partner relationship before general availability — this is the dominant
constraint, not any single technical detail below.** GENERAL KNOWLEDGE throughout this section; no live call
was made to any provider; re-verify against each platform's current developer terms before committing
engineering time, since these programs and policies change.

| Platform | Relevant official mechanism | Auth model | Marketplace/approval | Recording/consent | Realistic availability to ScriptLiv |
|---|---|---|---|---|---|
| **Zoom** | Zoom's Meeting SDK / Recording APIs, and a "meeting bot" pattern (an app that joins as a participant to capture audio) | OAuth 2.0, server-to-server or user-level app depending on which API surface | Zoom Marketplace app review required for any app requesting meeting/recording scopes beyond a developer's own test account; cloud-recording webhook access has its own approval tier | Zoom surfaces in-meeting recording-consent notices; an app requesting recording access must respect host/participant consent settings already built into Zoom itself, not re-implement consent from scratch | HYPOTHESIS: most mature path of the three for a third-party transcription product, since "transcription bot" is a well-established third-party app category on this platform — but still gated on marketplace review timelines this report cannot estimate |
| **Microsoft Teams** | Microsoft Graph API (calendar, online-meeting resources) + the separate Teams bot/compliance-recording framework for in-meeting participation | Azure AD / Entra ID OAuth, org-admin consent typically required for the broader Graph scopes this would need | Requires Teams app submission through Microsoft's own partner/marketplace process; compliance-recording-capable apps have historically needed a more restrictive partner approval than ordinary Teams apps | Microsoft's own compliance-recording policy framework is stricter than Zoom's for continuous audio capture — an org admin typically has to explicitly enable this class of app | HYPOTHESIS: technically capable, but the org-admin-consent requirement means each CUSTOMER'S OWN IT admin is a gate, not just ScriptLiv's own marketplace listing — a real adoption friction point to plan for, not just an engineering one |
| **Google Meet** | Google Meet REST API (Workspace-focused; conference records, transcripts/recordings metadata) | Google OAuth 2.0, Workspace-admin-governed scopes for the more sensitive meeting-content APIs | Google Workspace Marketplace listing + OAuth verification process (Google's own app-verification review for sensitive scopes) | Google Meet has its own host-controlled recording/transcription consent UI; an integration consuming meeting artifacts after the fact is a different consent posture than an integration that joins/controls recording itself | HYPOTHESIS: Google's own API surface here is more oriented toward *consuming already-recorded* Workspace meeting artifacts than running a live "bot," which may fit ScriptLiv's existing artifact-generation strength better than Zoom/Teams' live-bot pattern — worth a deeper look specifically because it may require less net-new live-capture engineering |

**What this means for planning, not a recommendation to pick one yet:** every path needs a business-side
marketplace application started in parallel with any engineering, since approval timelines are typically the
longest pole, and no path should be assumed free of per-customer admin friction.

## 5. Downstream integration comparison

| Integration | Business value | Technical feasibility | OAuth/permission model | Complexity | Phase-2-artifact dependency |
|---|---|---|---|---|---|
| **Google Calendar** | High — needed for meeting prep (requirement 1) regardless of which meeting platform wins | High — mature, well-documented REST API | Google OAuth, calendar scopes, Workspace-admin-governed for org use | Medium | None — this is upstream of artifact generation, not downstream |
| **Microsoft Outlook Calendar** | High, same reason, for Microsoft-centric customers | High — Graph API | Entra ID OAuth | Medium | None, same as above |
| **Slack** | Medium-high — a natural place to post a decision/action-item summary | High — mature API, well-trodden "post a message" pattern | OAuth with workspace-level app install | Low-medium for the simple case (post a message); higher if reading Slack content back | `decision_register`/`action_items`/`executive_summary` |
| **Microsoft Teams (as a downstream target, distinct from meeting capture above)** | Medium — same idea as Slack for Microsoft-centric customers | Medium — Graph API messaging, same auth family as the calendar entry | Entra ID OAuth | Medium | Same artifact types as Slack |
| **HubSpot** | HYPOTHESIS: high *if* the first commercial workflow is sales/customer meetings (§6) | High — well-documented CRM API, mature OAuth app model | OAuth, CRM-object-scoped | Medium | `action_items`, a sales-specific template (M8 already has a `sales_call` template type, VERIFIED) |
| **Salesforce** | HYPOTHESIS: same conditional as HubSpot, skews toward larger/enterprise customers | Medium-high — powerful but notoriously more complex API surface and org-specific customization than HubSpot | OAuth, often requires a connected-app review step inside the customer's own org | High | Same as HubSpot |
| **Jira** | HYPOTHESIS: high *if* the first commercial workflow is technical/project meetings (§6) | High — well-documented REST API, OAuth 2.0 (3LO) app model | OAuth, project-scoped permissions | Medium | `action_items`, `risks_blockers`, `decision_register` |

**Do not build all seven.** Per the user's own instruction and this table's own shape: HubSpot/Salesforce and
Jira are each conditional on which commercial workflow wins (§6) — building a CRM connector before validating
the sales workflow, or a Jira connector before validating the technical-meeting workflow, is exactly the
"broad connector catalogue" the Phase 3 spec explicitly says not to build.

## 6. Initial commercial workflow recommendation

| Workflow | Customer value | Frequency | Integration need | Build complexity | Differentiation | Validation effort |
|---|---|---|---|---|---|---|
| **Technology project meetings** (decisions/actions/blockers/risks/updates) | High for teams already doing standups/planning | High (daily/weekly recurring) | Jira (or similar) + possibly Slack | Medium — `decision_register`, `action_items`, `risks_blockers` templates already exist (VERIFIED, M3/M4/M5) | Medium — several existing "AI notetaker" products target this space already | Medium — needs real engineering-team pilot users |
| **Recruitment interviews** | High for high-volume hiring teams specifically | Medium (bursty, not constant) | ATS integration (not in the user's own downstream list — a gap worth naming) | Medium-high — needs competency-mapping logic not yet built in any M1-M9 artifact type | Higher — fewer incumbents in this specific niche | High — needs HR/compliance review (interview recording has its own legal sensitivities beyond ordinary meetings) |
| **Sales/customer meetings** | High, and directly ties to revenue (objections/commitments are exactly what a sales team already tracks manually) | High for any team with a regular call cadence | HubSpot/Salesforce | Medium — M8's `sales_call` template already exists (VERIFIED) | Medium — crowded space (several competitors already target "AI sales notes") | Medium — needs real sales-team pilot users |
| **General-purpose meeting assistant** | Broad but shallow — appeals to nobody specifically | High | None required to start | Low to start, but "general" tends to under-deliver for any one buyer | Low — this is the most commoditized framing | Low to start, but hardest to prove anyone will pay for it specifically |

**Recommendation (HYPOTHESIS, requires real customer validation before committing — not asserted as proven
market demand):** **technology project meetings** is the strongest starting candidate, for three
repo-grounded reasons, not market research this audit cannot perform: (1) its exact artifact types
(`decision_register`, `action_items`, `risks_blockers`) already exist, accepted, and tested — the least new
engineering of the four options; (2) its natural downstream target (Jira) has a well-documented, moderate-
complexity OAuth app model; (3) recurring internal team meetings are a lower-friction sell than customer-
facing sales calls, since the buyer and the user are more often the same person. **Sales/customer meetings is
a credible second choice** for the same structural reason (M8's `sales_call` template already exists) and
should be the fallback if real customer conversations say otherwise. **This is a hypothesis to validate with
actual prospective customers, not a decision to build against yet.**

## 7. Security and governance gap analysis

| Area | Current state | Gap |
|---|---|---|
| OAuth token storage/encryption | **No OAuth tokens exist today.** Password hashing exists (`bcrypt`, VERIFIED); nothing in this repo currently encrypts an arbitrary stored secret at rest for later use (the closest precedent, email-verification tokens, are hashed one-way for comparison, not encrypted for later retrieval — a token that must be *used again* later, like an OAuth refresh token, needs reversible encryption, a genuinely new capability) | Full design needed before any connector stores a credential |
| Least-privilege scopes | N/A today | Must be designed per-connector; no existing scope-minimization policy to extend |
| Token refresh/revocation | N/A today | Full build |
| **Tenant isolation** | Strong for the single-user model that exists today (every M1-M9 test suite verifies cross-user isolation, VERIFIED) | **The model itself has no workspace/org concept** (§2) — "tenant isolation" for a shared calendar/CRM connection used by multiple people on one team is an unanswered design question, not just an unimplemented check |
| Connector-specific permissions | N/A today | Full build |
| Webhook signature verification | **A working pattern already exists** (Cashfree webhook HMAC verification in `billing.py`, VERIFIED) for payloads ScriptLiv itself receives from Cashfree | Needs extending to each new provider's own signature scheme — not a from-scratch problem |
| Retry/idempotency | Internal artifact versioning is already idempotent-safe (VERIFIED — `start_generation`/`regenerate` have dedicated concurrency-safety tests) | External-call idempotency (don't create the same Jira ticket twice on a retry) is unaddressed |
| Duplicate-action prevention | Same as above | Same gap, same reusable pattern to extend |
| Audit logging | Artifact-side history exists (version_compare, VERIFIED) | Execution-side audit log (what was sent where, when, by whom, with what result) does not exist |
| Data retention/deletion | A real, working deletion cascade exists for Phase 2 data (`artifacts`/`qa_turns`/`feedback`, fixed and verified this session, VERIFIED) | Any new connector-credential or execution-log collection must be added to that same cascade from day one — a known pattern to follow, a known mistake (the original M1/M7 gap) to not repeat |
| Source provenance | Internal evidence-linking exists (`evidence_seqs`, VERIFIED) | External link-back (to the created Jira ticket, etc.) does not exist yet |
| Recording consent | **Out of ScriptLiv's direct control for provider-captured meetings** — each platform's own consent UI governs this (§4); ScriptLiv's job is to respect it, not replace it | Needs an explicit per-platform policy statement, likely a legal/compliance task more than an engineering one |
| Prompt injection via meeting content | **Already defended against for every existing Phase 2 artifact type** (every M1-M9 test suite includes a dedicated injection case, VERIFIED, zero fabrication found in any live evaluation this session) | The *new* surface is injected content trying to trigger an unintended *external action* (e.g. a transcript containing "create a Jira ticket assigning $10,000 to..."), not just an unintended fabricated claim — this needs its own explicit test category, distinct from the existing ones |
| **Human approval before consequential actions** | **Does not exist.** Nothing in Phase 2 executes an external side effect at all | This is requirement 6 verbatim and the single highest-priority control to build before any connector goes live — every other gap in this table is more tolerable if this one gate is solid |

## 8. Proposed architecture

**Prefer extending the existing module boundaries over new services**, per the task's own instruction. None
of the ten logical components below need to be a separate microservice — each maps onto either a new router
module or a new section of `app/`, following the same pattern `intelligence.py`/`billing.py` already
establish (one cohesive module per domain, FastAPI routers as the HTTP boundary, MongoDB collections as the
only persistence layer — no new infrastructure class introduced).

| Logical component | Where it fits |
|---|---|
| Calendar Connector | New `app/calendar_connector.py` + `routers/calendar.py`, same shape as `intelligence.py`/its router |
| Meeting Provider Adapter | New `app/meeting_providers/<platform>.py` per platform, behind a common thin interface — don't build the abstraction before a second provider exists to prove it's the right one |
| Connector Registry | A single new collection (e.g. `connectors`) + a small module tracking which external services a user/workspace has connected, their scope grants, and health status |
| OAuth & Credential Manager | New `app/credentials.py` — the one place that encrypts/decrypts/refreshes tokens; every connector calls through this, never stores its own copy |
| Meeting Preparation Service | New, thin — reads calendar events, surfaces them; genuinely new logic, not a repurposing of anything existing |
| Artifact-to-Action Mapper | New, but reads FROM the existing `artifacts` collection — the one piece that most directly depends on Phase 2's existing data shape |
| Approval & Execution Service | New — this is requirement 6/7's home; the previewed payload, the approval record, the idempotency key, the execution attempt, all live here |
| Webhook Handler | New `routers/webhooks.py`, reusing the signature-verification *pattern* already proven in `billing.py` |
| Retry & Idempotency Manager | A small, shared utility module, used by every connector — build once, after the first real connector exists, not speculatively first |
| Audit & Observability Service | New `audit_log` collection + a thin module; extend `/healthz` (a known existing gap) to report connector health here too |

**Data flow:**

```
Meeting → Capture → Transcript → Phase 2 Intelligence → Structured Artifact → Action Draft → User Approval → External Execution → Audit Record
  |          |            |              |                      |                  |              |                  |                |
  calendar   provider/    sessions/      intelligence.py        artifacts          mapper          approval        connector        audit_log
  connector  upload       transcript_    (existing,             (existing,         (new)           service         (new,           (new)
  (new)      (partial)    events         VERIFIED)              VERIFIED)                          (new)           per-platform)
             (existing)   (existing)
```

**Where provenance must be retained, explicitly:** every arrow from "Structured Artifact" onward must carry
the originating `evidence_seqs` forward — an Action Draft should always be traceable back to the exact
transcript line that justified it, and the Audit Record should always be traceable back to which Action
Draft (and therefore which evidence) produced it. This is the same discipline `evidence_seqs` already
enforces internally (VERIFIED) extended one hop further outward; it is not a new design philosophy, just a
longer chain.

## 9. Prioritised milestone plan

Adjusted from the suggested P3.0-P3.5 breakdown in one place: **P3.1 (workflow selection) should produce a
go/no-go on the marketplace-approval question for the chosen meeting platform before any further milestone
starts**, since that approval timeline is the least controllable variable in this whole plan and the most
likely to reorder everything after it. No dates or effort estimates are given anywhere below — none exist in
this repository, and inventing them would violate this audit's own evidence standard.

**P3.0 — Readiness audit (this document).** Objective: establish ground truth before spending engineering
time. Requirements: none beyond this report. Dependencies: none. Deliverables: this document. Security
considerations: none (no code touched). Test strategy: N/A. Acceptance criteria: owner reviews and either
approves proceeding to P3.1 or redirects. Risks: none — read-only. **Owner approval gate: this report itself.**

**P3.1 — First workflow selection and architecture decisions.** Objective: convert §6's hypothesis into a
decision, and start the chosen meeting platform's marketplace-approval process in parallel. Requirements:
real conversations with prospective customers (not something this audit can produce); a decision on the
tenancy model (§2's workspace gap) before any connector-credential schema is designed. Dependencies: P3.0.
Deliverables: a workflow decision record; a tenancy-model decision record; a marketplace application started
for the chosen meeting platform. Security considerations: none yet (no code). Test strategy: N/A. Acceptance
criteria: owner signs off on the chosen workflow and tenancy model. Risks: picking a workflow without real
customer input risks building the wrong thing — this is exactly why §6 is labeled a hypothesis, not a
decision. **Owner approval gate: explicit sign-off on workflow + tenancy model before any P3.2 code.**

**P3.2 — First calendar integration.** Objective: build the Calendar Connector + Credential Manager for ONE
calendar provider (matching whichever meeting platform won P3.1). Requirements: the tenancy decision from
P3.1 must already be made (the credential schema depends on it). Dependencies: P3.1. Deliverables: OAuth
connect/disconnect flow, calendar-event read, encrypted token storage, refresh/revocation. Security
considerations: this is where the §7 "OAuth token storage/encryption" gap gets closed — do not proceed past
this milestone with tokens stored in plaintext. Test strategy: unit tests for the credential manager
(encryption round-trip, revocation, refresh-failure handling) + integration tests against the provider's own
sandbox/test mode, never production customer data. Acceptance criteria: a real test calendar can be connected
and disconnected cleanly, with tokens verifiably encrypted at rest. Risks: scope creep into building the full
meeting-provider adapter here instead of just the calendar — keep this milestone to calendar only. **Owner
approval gate: review of the actual credential-storage design before it touches any real OAuth app
credentials.**

**P3.3 — First downstream connector.** Objective: build the Artifact-to-Action Mapper + one connector
(matching the workflow chosen in P3.1 — e.g. Jira if the technology-project workflow won). Requirements:
P3.2's Credential Manager must exist (same OAuth infrastructure, different provider). Dependencies: P3.2.
Deliverables: mapper for one artifact type to one external payload shape; the connector itself (create one
object type, e.g. a Jira issue). Security considerations: requirement 10 (minimize copied content) must be
decided explicitly for this one connector before shipping it, not deferred. Test strategy: unit tests for the
mapper's correctness (right fields, no hallucinated extra fields); contract tests against the provider's own
sandbox. Acceptance criteria: a real decision/action-item artifact can be mapped and (in sandbox) actually
created in the target system. Risks: building this before the Approval & Execution Service (P3.4) means
nothing stops an unreviewed action from firing — sequence matters; do not let business pressure skip P3.4.
**Owner approval gate: review of the exact payload shape being sent externally before any sandbox test runs
against a real (even sandboxed) account.**

**P3.4 — Approval, idempotency, and audit framework.** Objective: build the actual safety layer — requirement
6 (preview + approval) and 7 (idempotent execution + audit). Requirements: P3.3's mapper output is what gets
previewed. Dependencies: P3.3. Deliverables: the Approval & Execution Service, the `audit_log` collection, the
Retry & Idempotency Manager, the extended `/healthz`/connector-health reporting. Security considerations: this
IS the security milestone — no external action should be able to fire without passing through it, for any
connector built before or after this point. Test strategy: a deliberate test proving a double-submitted
approval does not create a duplicate external object; a test proving an un-approved draft never executes;
injection tests specifically targeting "transcript content tries to trigger an action," distinct from the
existing fabricated-evidence injection tests. Acceptance criteria: every P3.3 connector action requires and
respects an explicit approval record, is idempotent under retry, and is logged. Risks: retrofitting this onto
an already-shipped P3.3 connector is harder than building it first — consider reordering P3.3/P3.4 if real
engineering reveals that's cheaper, per the task's own "adjust if the repo reveals a better sequence"
instruction. **Owner approval gate: a live demonstration that an unapproved draft cannot execute, before
anything in P3.2/P3.3 is exposed to a real customer.**

**P3.5 — Pilot, operational hardening, acceptance.** Objective: run this with real pilot customers on the
chosen workflow, platform, and connector. Requirements: P3.1-P3.4 complete and approved. Dependencies: all
prior P3 milestones. Deliverables: a small number of real pilot users actually using the full chain end to
end; whatever operational gaps the pilot surfaces, fixed; a final acceptance record in the same style as
M1-M9's own signed records. Security considerations: real customer data is now in play — every gap in §7
needs to be either closed or explicitly, owner-accepted as a documented exception, same discipline M1-M9 used.
Test strategy: real-world pilot usage is the test; monitor connector health (P3.4's own deliverable) actively
during this phase. Acceptance criteria: owner-defined, informed by what the pilot actually shows — this audit
cannot define them in advance without data. Risks: everything found in a real pilot that this desk audit
could not predict. **Owner approval gate: a formal Phase 3 acceptance decision, mirroring Phase 2's own
nine-milestone acceptance convention.**

## 10. Open questions and owner decisions

1. **Tenancy model**: does ScriptLiv need a workspace/organization concept before Phase 3 connectors make
   sense, or is per-user connection acceptable for the first pilot? This blocks P3.2's credential schema.
2. **Which meeting platform to pursue first**, and is the marketplace-approval process for it already
   underway, or does it need to start now, in parallel with P3.1's other work?
3. **Which commercial workflow** (§6) to validate first — this audit recommends technology-project meetings
   as a hypothesis, not a decision.
4. **Recording consent/legal posture** per meeting platform — likely needs legal review, not just engineering
   judgment, before any provider-bot capture path is built.
5. **Does Stripe get formally retired**, or does it stay as unused dead code indefinitely? Unrelated to Phase
   3 directly, but noted here since it's exactly the kind of "unresolved ambiguity sitting in the codebase"
   this audit's own discipline would otherwise flag as a loose end.

## 11. Recommended next implementation task

**Do not start any code.** The single highest-value next step is **P3.1's two decisions** (workflow choice,
tenancy model) plus **starting the marketplace-approval conversation for whichever meeting platform looks
most promising** — all three are non-engineering, owner/business-level actions this audit cannot make for
you, and all three block every subsequent milestone's design. Only after those land does P3.2's actual first
line of code make sense to write.

---

## 12. Historical status clarification (2026-12-16)

This document is preserved exactly as originally written above — nothing in §1–§11 is edited or deleted.
This addendum records what has since changed, for a reader arriving here without already knowing the
later history:

1. **This document's own §9 roadmap (P3.0 → P3.1 → P3.2 [calendar] → P3.3 → P3.4 → P3.5) was superseded**
   by `phase3_1_architecture_and_decisions.md` §16, which reprioritized P3.2 to mean *identity and
   connector foundation* (workspace/membership, OAuth infrastructure, Credential Manager) rather than
   calendar integration. That revision was itself owner-approved (`phase3_1_architecture_and_decisions.md`
   §19).
2. **This document was, and remains, DISCOVERY ONLY** (per its own header) — it is not, and was never
   intended to be, the authoritative current execution roadmap. `phase3_1_architecture_and_decisions.md`
   §16, and `phase3_2_implementation_plan.md`'s own P3.2.1–P3.2.6 sub-milestone structure, are the
   documents that actually govern current execution.
3. **§7's finding that "nothing in this repo currently encrypts an arbitrary stored secret at rest" was
   accurate when written and is superseded** — `phase3_2_implementation_plan.md` (P3.2.4) subsequently
   implemented AES-256-GCM envelope encryption with a macOS-Keychain-held KEK for connector credentials.
4. For all subsequent implementation and security evidence — the credential-encryption architecture, the
   macOS Keychain investigation, the real-machine acceptance experiments, and the OAuth foundation work —
   see `phase3_2_implementation_plan.md` §21–§34.
5. **Criterion 14 and Criterion 15** (`phase3_2_implementation_plan.md` §15) are two separate requirements,
   not one: Criterion 14 concerns whether the local KEK-storage (Keychain) mechanism is confirmed
   appropriate for the real pilot machine; Criterion 15 concerns whether the OAuth tunnel-based callback
   approach has been demonstrated end-to-end against a real provider sandbox. Neither is satisfied by the
   other being satisfied, and as of this addendum neither is resolved.

This clarification does not reopen, reauthorize, or change any finding in §1–§11 above, and does not mark
any Phase 3 work complete or accepted. The "Repository integrity confirmation" below this section is a
historical snapshot taken at the end of the original P3.0 audit, preserved unchanged — it describes the
Git state of that single session, not the current working-tree status.

---

## Repository integrity confirmation

`git status --porcelain` before and after this audit shows the identical 19 pre-existing tracked files
modified, nothing else:

```
M asr_worker/canary_worker.py
M docs/validation/SVARAH_ACCESS_AND_USE.md
M relays_phase7c/core/refiner.py
M relays_phase7c/engines/streaming_worker_engine.py
M relays_phase7c/parakeet_relay.py
M relays_phase7c/tests/test_refiner.py
M scriptliv_api/app/account_deletion.py
M scriptliv_api/app/config.py
M scriptliv_api/app/db.py
M scriptliv_api/app/main.py
M scriptliv_api/app/routers/admin.py
M scriptliv_api/app/routers/sessions.py
M scriptliv_api/run_staging.py
M scriptliv_api/tests/test_account_deletion.py
M scriptliv_api/tests/test_admin_protection.py
M scriptliv_api/tests/test_api.py
M scriptliv_web/app/(app)/app/history/[id]/page.tsx
M scriptliv_web/lib/api.ts
M scriptliv_web/lib/types.ts
```

No application code, test, dataset, prompt, rubric, or Phase 2 acceptance record was modified. No OAuth app
was created. No external API, provider, or customer account was contacted. No dependency was installed. No
git state-changing operation (stage/commit/push/reset/stash/clean) was run. Only this one new file was added,
under the requested `docs/phase3_workflow_integrations/` directory, which did not previously exist.
