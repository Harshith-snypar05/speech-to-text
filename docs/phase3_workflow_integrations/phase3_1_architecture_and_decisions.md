# ScriptLiv Phase 3.1 — Product & Architecture Decisions

**Status: PROPOSED. Nothing in this document is approved.** Every recommendation below carries its own
`Status: Requires owner approval` — none are self-approving, none infer approval from being well-reasoned.
This is a decision-and-documentation phase only; no connector code, migration, or schema was created.

**Labels:** VERIFIED (read directly from this repo's current code/config), GENERAL KNOWLEDGE (publicly
documented platform behavior, not verified via a live call), HYPOTHESIS (explicitly requires validation),
NOT FOUND (checked, absent).

---

## 1. Executive summary

Four decisions block everything downstream: **tenancy model** (workspace vs. personal), **first commercial
workflow** (technology-project vs. sales meetings), **first meeting platform to investigate** (Zoom/Teams/
Meet), and **OAuth credential architecture** (how a token gets encrypted, stored, and revoked). This
document proposes an answer to each, grounded in what `docs/phase3_workflow_integrations/phase3_readiness_
audit.md` (P3.0) already found and in this document's own fresh read of the current codebase — and labels
every one of them as requiring your explicit sign-off, per your own instruction not to self-approve.

The headline technical finding, confirmed by re-reading the actual billing code (not assumed from the P3.0
audit, which looked at a different branch): **Stripe is not dead code on this branch.** It's a real, tested,
reachable webhook endpoint and payment path (`routers/billing.py`'s `/billing/webhook`, `retry_invoice`,
`payment_method`), functionally inert only because no live Stripe key is configured. This is a materially
different finding from `phase2_intelligence`-adjacent reports characterizing it as unused — see §15.

## 2. Current-state findings (re-verified for this document, not copied from P3.0)

- **Tenancy (VERIFIED, unchanged since P3.0):** zero `workspace`/`organization`/`team_id` concept anywhere in
  `app/`. Every collection is scoped by a single `user_id`/`owner_id`.
- **Billing provider: Cashfree is the intended/current payment gateway (CORRECTED 2026-12-11 — see §15 for
  full detail; this bullet was previously ordered to lead with Stripe, which wrongly implied it was the
  selected provider).** Cashfree has a complete, wired implementation: checkout/subscription creation
  (`payments_cashfree.checkout_session`), cancellation (`cancel_subscription`), status read
  (`subscription_status`), webhook signature verification (`verify_webhook`) behind its own dedicated
  `POST /billing/webhook/cashfree` route, and reference-based order/subscription event parsing
  (`parse_reference`) — all VERIFIED, all called from `routers/billing.py`. 26 tests touch it directly
  (`test_payments_cashfree.py` 15, `test_hardening.py` 7, `test_invoice.py` 4). Sandbox by default
  (`CASHFREE_LIVE` unset/`0`); a self-check (`config.py::production_problems`) refuses a live deploy if
  `CASHFREE_LIVE=1` but the configured App ID is still a test-prefixed key. **Classification: functional,
  sandbox-only — no evidence anywhere in this repo that live Cashfree keys have ever been configured or a
  real transaction processed.** Do not claim production-readiness beyond that.
- **Stripe dependency (VERIFIED, re-checked specifically for this document — corrects P3.0's reliability-
  refactor-branch characterization, and is explicitly NOT the selected billing provider — see §15):**
  - Backend: `app/payments.py` (the Stripe adapter) is actively called from `app/routers/billing.py` at
    `retry_invoice()`, `configured()` (gates every Stripe-shaped branch), `payment_method()`, and
    `verify_webhook()` inside a dedicated, routed endpoint `POST /billing/webhook` (line 299) — distinct from
    Cashfree's own `POST /billing/webhook/cashfree` (line 324). This is wired, reachable code, not an orphan
    — **but being wired and reachable does not make it the selected provider; it is not.**
  - It is **functionally inert** only because `STRIPE_SECRET_KEY`/`STRIPE_PRO_PRICE_ID`/
    `STRIPE_ADDON_PRICE_ID`/`STRIPE_WEBHOOK_SECRET` are never set — `payments.configured()` is always `False`
    in every environment this repo has, by design, per the code's own comment ("which is exactly the point").
  - **Real automated test coverage exists**: `test_webhook.py` (6 tests), `test_payment_failure.py` (11
    tests) exercise Stripe-shaped webhook/payment-failure paths — **17 tests, fewer than Cashfree's 26, and
    test coverage alone does not establish active commercial use or provider selection.**
  - Frontend: **zero Stripe-specific code.** `scriptliv_web/lib/cashfree.ts` has exactly one comparative
    comment mentioning Stripe; no Stripe SDK, route, or component exists on the frontend.
- **Action-execution surface (VERIFIED):** no external side-effect code exists anywhere — `submit_feedback`
  (M9) is a reaction mailbox, not an execution path; nothing in this repo has ever called out to Jira, Slack,
  a calendar, or any meeting platform.
- **Auth primitives available to reuse (VERIFIED):** JWT bearer auth (`current_user`), an email-verification
  gate (`verified_user`), an admin allowlist (`admin_user`) — all single-user-scoped today, all extendable
  but none workspace-aware as written.

## 3. Product workflow recommendation

**Decision:** pursue **technology project meetings** as the first commercial workflow; treat **sales/customer
meetings** as the validated fallback.

**Context:** P3.0 already found `decision_register`, `action_items`, and `risks_blockers` (M3/M4/M5) are
accepted, tested artifact types that map directly onto this workflow's steps 4-7; M8's `sales_call` template
is the equivalent precedent for the fallback.

**Alternatives considered:** recruitment interviews (higher differentiation, but needs net-new competency-
mapping logic and HR/legal review this repo has no precedent for); general-purpose assistant (lowest
build cost, but P3.0 already judged it the weakest differentiation and hardest to validate commercially).

**Reasoning:** least new artifact-generation engineering of the four options; Jira's OAuth/API complexity is
moderate (§8); internal recurring team meetings are typically a lower-friction initial sale than customer-
facing calls, since buyer and user are more often the same person.

**Security implications:** none specific to the workflow choice itself; the *downstream connector* chosen as
a consequence (Jira) carries its own implications, covered in §8/§10.

**Consequences:** committing engineering time to Jira-shaped mapping logic (§8) before validating the sales
workflow's HubSpot/Salesforce mapping; if customer evidence contradicts this choice, that mapping work would
need to be redone for the fallback workflow instead.

**Customer evidence required before treating this as validated, not assumed (HYPOTHESIS until done):**
real conversations with prospective technical-team customers confirming (a) they currently track decisions/
action items/risks manually in a tool ScriptLiv could draft into, (b) which tool specifically (Jira is an
assumption, not a confirmed customer preference), (c) willingness to pay for this specifically, not just
interest. **Status: Requires owner approval** (of the workflow choice; the evidence-gathering itself is a
business action outside this document's scope to perform).

## 4. Workspace and tenancy architecture

**Decision:** adopt a workspace-first model, coexisting with the current single-user model via an **implicit
personal workspace per existing user**, not a destructive migration.

**Context:** every Phase 3 connector (calendar, Jira, etc.) is naturally a resource one team shares, not one
person owns in isolation — P3.0 already flagged this as the single biggest tenancy gap.

**Proposed model:**
- A `Workspace` can contain multiple `User`s, via `WorkspaceMembership` (many-to-many).
- A `User` can belong to multiple `Workspace`s.
- Roles, smallest sufficient set (per your own instruction to recommend the minimum, not assume the four
  suggested roles are final): **Owner** (one per workspace, can delete the workspace, manage billing/
  connectors), **Admin** (can manage members and connectors, cannot delete the workspace or remove the
  Owner), **Member** (can use connectors the workspace has configured, can request external actions, cannot
  configure new connectors), **Viewer** (read-only on transcripts/artifacts, cannot request any external
  action). Four roles, matching what you asked to evaluate — none merged or dropped, because each maps to a
  genuinely distinct capability boundary (configure vs. use vs. read-only), not to organizational hierarchy
  for its own sake.
- **Connection ownership vs. execution permission are separate**, per your explicit instruction: a workspace
  OWNS a connector credential (e.g. "the team's Jira connection"), but whether a given Member can *trigger*
  an action through it is a separate grant, checked at proposal-approval time (§6), not at connection time.
- **Personal connections** (e.g. a user's own calendar) are scoped to that `User`, not the `Workspace` —
  visible/usable only by them, never implicitly shared with workspace-mates.
- **Coexistence with the current model:** every existing `user_id`-scoped document (sessions, artifacts,
  qa_turns, feedback, subscriptions, usage) keeps its current shape. A user's "personal workspace" is not a
  new document that must be created and migrated for every existing account — it can be a **virtual,
  zero-storage default**: when no explicit `workspace_id` is present on a request, the system treats the
  calling `user_id` as its own personal workspace, with that user as its sole Owner. **No existing data moves
  and no existing document gains a new field until this is explicitly approved and scoped as its own task.**
- **Member removal:** removing a Member from a workspace must only remove their *membership* (and personal
  connections stay personal, untouched); workspace-owned connectors, artifacts, and audit records must never
  be deleted as a side effect of a membership change — this needs its own explicit check in the removal code
  path, not an assumption that cascading-delete-by-default is safe (the account-deletion cascade fixed this
  session for M9 is the right pattern to study, specifically for how it scopes deletes narrowly, not as a
  precedent to copy literally).
- **Workspace deletion / connector revocation:** needs its own explicit lifecycle (who can delete a
  workspace; what happens to artifacts generated under it; does revoking a connector block only *future*
  actions or also retract anything in flight) — **not fully designed here**, flagged as an open question for
  §17, since getting this wrong has real data-loss risk and deserves its own focused design pass.

**Alternatives considered:** keep the single-user model and bolt a "shared connector" flag onto individual
users (rejected — doesn't actually solve multi-person access, just fakes it); a heavier, Slack-style
workspace-as-first-class-tenant-boundary-for-everything model (rejected for now as premature — Phase 2
artifacts don't need to become workspace-scoped just because connectors do).

**Security implications:** role checks must be enforced server-side on every connector-use and action-
approval call, never inferred from UI state alone (same discipline every existing M1-M9 router already
follows for `owner_id` checks — extend it, don't invent a new pattern).

**Consequences:** every new Phase 3 collection needs a `workspace_id` (or an explicit "personal" marker) from
day one; retrofitting it later onto an already-shipped connector would be expensive.

**Status: Requires owner approval.**

## 5. User roles and permissions

| Role | Manage workspace/billing | Manage connectors | Use connectors / request actions | Approve actions | Read transcripts/artifacts |
|---|---|---|---|---|---|
| Owner | Yes | Yes | Yes | Yes | Yes |
| Admin | No (cannot delete workspace) | Yes | Yes | Yes | Yes |
| Member | No | No | Yes (request only) | HYPOTHESIS — may need to be Admin/Owner-only, an open question for §17 | Yes |
| Viewer | No | No | No | No | Yes |

**Status: Requires owner approval**, specifically on whether Members can approve their own proposed actions
(leaning no, per §6's "AI cannot approve its own proposals" principle extended to "a requester approving
their own request" being a weaker but related self-approval risk) — flagged, not decided, here.

## 6. Meeting-provider strategy

**Decision:** investigate **Google Meet first**, without committing to it as final.

**Context (GENERAL KNOWLEDGE, re-stated from P3.0 with the specific angle you asked for):** Google Meet's
relevant API surface (Workspace-focused conference-records/transcripts/recordings metadata) is oriented
toward **consuming already-captured meeting artifacts after the fact**, not running a live participant bot
the way Zoom's Meeting SDK or Teams' compliance-recording bot framework are designed to. Zoom and Teams both
center on an app that *joins* the meeting as (or alongside) a participant; Meet's API leans toward "the
meeting already happened in Google's own infrastructure, here's its record."

**Why this fits the proposed workflow specifically:** ScriptLiv's entire existing strength (M1-M9) is
artifact generation from a transcript that already exists — Meet's API shape requires less net-new
live-capture engineering to reach that starting point than Zoom/Teams' bot-join model does. This is a fit
argument, not a claim that Meet is easier end-to-end (its own OAuth-verification and Workspace-admin-consent
requirements are real, GENERAL KNOWLEDGE, same caveat as P3.0 — not independently re-verified here).

**Comparison table (same three platforms as P3.0, refined with the dimensions you asked for):**

| Dimension | Zoom | Microsoft Teams | Google Meet |
|---|---|---|---|
| Official API/SDK | Meeting SDK, Recording APIs, bot-join pattern | Microsoft Graph (calendar/online-meeting) + separate compliance-recording bot framework | Google Meet REST API (conference records/transcripts/recordings) |
| Meeting access model | Live bot joins as participant | Live bot joins, compliance-recording tier is more restrictive | Artifact-oriented — reads records of meetings that already happened in Workspace |
| Transcript/recording availability | Via the bot's own capture, or Zoom's own cloud recording | Via Graph, gated by org settings | Via the Meet API directly, if the org has it enabled |
| Bot participation limitations | Established third-party category; still marketplace-gated | Org-admin must explicitly enable this app class | Not applicable in the same sense — less live-bot-shaped |
| OAuth model | OAuth 2.0 | Entra ID OAuth, often org-admin consent | Google OAuth 2.0, Workspace-admin-governed for sensitive scopes |
| Marketplace/app-review | Zoom Marketplace review | Teams app submission, stricter tier for compliance-recording | Workspace Marketplace listing + Google's sensitive-scope verification |
| Consent/privacy | Zoom's own in-meeting consent UI | Microsoft's compliance-recording policy framework | Google's host-controlled recording/transcript consent |
| Fit with the proposed workflow | Good — but adds live-bot engineering ScriptLiv doesn't have yet | Good, same caveat, plus org-admin friction per customer | Best structural fit — see reasoning above |

**Customer evidence required before final commitment (HYPOTHESIS, not yet gathered):** which platform(s)
prospective technology-project-meeting customers actually use daily — this is likely to vary by customer and
may force supporting more than one eventually, but the *first* one to build should be chosen by where real
pilot customers already are, not by this document's own structural-fit argument alone.

**Status: Requires owner approval** (on investigating Meet first; not a final platform commitment).

## 7. Calendar integration strategy

**Decision:** prioritize **Google Calendar** for the first pilot, pairing naturally with the Meet
investigation in §6; read-only scope is sufficient to start.

**Permissions actually required:** read access to calendar events (title, time, attendee list) — nothing
here requires write access to the user's calendar, since meeting *preparation* means reading upcoming events,
not creating or modifying them. **Recommend the smallest viable scope**: a read-only calendar scope, not the
broader read-write scope Google also offers.

**How meeting preparation would work:** read upcoming events within a bounded window (e.g. next 24-48 hours,
a parameter, not a hardcoded assumption), surface them to the user, let them associate an event with a
ScriptLiv session when they start recording — this is additive to the existing session-creation flow
(`sessions.py`, VERIFIED), not a replacement for it.

**How calendar events map to ScriptLiv sessions:** a new `CalendarEventReference` (§10) links one calendar
event to zero-or-one ScriptLiv sessions — zero until a recording actually happens, one once it does. Never
the reverse direction (a session doesn't need to know about every calendar event that didn't become a
recording).

**Participant information handling:** calendar attendee lists typically include email addresses of people
outside ScriptLiv entirely — **do not persist a full attendee list by default**; store only what's needed to
label a session meaningfully (e.g. attendee count, or names if the user explicitly opts in), consistent with
requirement 10's minimization principle from P3.0. This needs an explicit per-field decision, not a blanket
"store everything the calendar API returns."

**Connection revocation effect on previously retrieved information:** revoking calendar access must stop
*future* reads immediately; it should **not** retroactively delete already-created `CalendarEventReference`
records or the sessions they're linked to — those are now ScriptLiv's own data, created with permission at
the time, same principle as how M9's deletion cascade only ever deletes what's explicitly requested, never
implicitly inferred. This needs its own explicit test once built (mirroring the sibling-isolation tests
written for the M9 deletion fix).

**Status: Requires owner approval.**

## 8. Downstream integration strategy

**Decision:** Jira, **draft-only**, as the first downstream connector. No external write (even in sandbox) is
enabled during P3.1, P3.2, or draft-only P3.3, per your explicit instruction.

**Comparison (value-focused, not a connector catalogue):**

| Integration | Value for the chosen workflow | Recommend building now? |
|---|---|---|
| **Jira** | Direct — `action_items`/`risks_blockers`/`decision_register` map naturally onto issues | Yes, draft-only |
| HubSpot/Salesforce | HYPOTHESIS, conditional on the sales-workflow fallback (§3), not the current primary workflow | No — would be building the "broad connector catalogue" your own instruction says to avoid |
| Slack | Plausible secondary notification channel for either workflow, but not a task-creation target | No — not now; revisit after Jira proves the pattern |
| Microsoft Teams (as downstream) | Same reasoning as Slack | No, same reason |

**Jira-specific assessment:**
- **OAuth requirements:** Jira Cloud's OAuth 2.0 (3LO) app model, GENERAL KNOWLEDGE, project-scoped
  permissions requested at authorization time.
- **Project/issue permissions:** a connected account needs "create issue" permission on whichever project(s)
  the workspace designates — this should be an explicit, visible setting, not inferred from whatever projects
  the connecting user happens to have access to.
- **Task-creation capabilities / required fields:** Jira issues require at minimum a project, issue type, and
  summary; description, assignee, and due date are commonly optional depending on the project's own
  configuration — ScriptLiv cannot assume a fixed required-field set across every customer's Jira project
  without reading that project's own field configuration first (a real API call this document does not make).
- **Mapping action items → issues:** one `action_items` entry → one proposed issue (summary from the item's
  own text, description citing the source evidence); do not attempt to merge multiple action items into one
  issue or split one action item into several — 1:1 is the simplest, most auditable mapping to start with.
- **Missing owner/due date:** an action item with `owner: null` or `due_date: null` (the honest, already-
  accepted M4 behavior, never invented) should produce a draft issue with **no assignee / no due date set** —
  never a guessed one. The draft preview must visibly show these as unset, not silently omit the fields.
- **Duplicate prevention:** needs an idempotency key per proposed action (§6/§10) — re-approving or retrying
  the same `ActionProposal` must never create a second Jira issue.
- **Update vs. create:** **recommend create-only for the first version.** Updating an existing Jira issue
  from a later meeting raises its own correctness questions (which issue, has it since been edited by a
  human in Jira, would ScriptLiv's update clobber that) that are out of scope for a draft-only first pass.
- **Source transcript/evidence references:** every proposed issue's description must cite the originating
  artifact id, version, and `evidence_seqs` — the same provenance chain described in P3.0 §9/§8, extended one
  hop into the Jira issue body itself (e.g. a link back to the ScriptLiv artifact, or the quoted evidence
  text) so a reader of the Jira issue can trace it back without needing ScriptLiv open.
- **Approval requirement:** absolute — no issue is created without passing through the Approval & Execution
  Service (§6), draft-only in P3.1-P3.3 meaning no issue is created at all yet, period, not even an approved
  one.

**Status: Requires owner approval.**

## 9. External-action safety architecture

**This is the architecture most load-bearing for everything else — see §14 for why it's treated as a
precondition, not just one more feature.**

**The six-stage separation, as specified:**
1. **AI artifact generation** — already exists (M1-M9, VERIFIED). Unchanged by Phase 3.
2. **Action proposal generation** — new. Reads an existing artifact, produces an `ActionProposal` (§10). Pure
   transformation, no side effect, no external call.
3. **User review** — new. A human looks at the exact payload that would be sent externally, before anything
   happens.
4. **Permission validation** — new. Checks the reviewing/approving user's role (§5) and the workspace's
   connector-permission grant (§4), server-side, every time — never trusted from client state.
5. **External action execution** — new. The only stage that makes a real outbound call, and only after 2-4
   have all passed.
6. **Execution result recording** — new. Success or failure, either way, written to `ExternalActionAudit`
   (§10) — never silently dropped.

**Action lifecycle (as specified, with cancellation/expiration added):**

```
PROPOSED → PENDING_APPROVAL → APPROVED → EXECUTING → SUCCEEDED
                            ↘ REJECTED            ↘ FAILED
                            ↘ EXPIRED (if left pending past a time limit — prevents a stale
                                        draft from being approved weeks later against since-
                                        changed project/permission state)
APPROVED → CANCELLED (if cancelled after approval but before execution starts)
```

**Fields every `ActionProposal`/`ActionExecution` pair must preserve (as specified, mapped onto §10's
entities):** source meeting/session id, source artifact id + version, supporting `evidence_seqs`, proposed
destination (e.g. "Jira project X"), proposed operation (e.g. "create issue"), affected fields (the exact
draft payload), requesting user, approving user, approval timestamp, execution status, external provider
reference (e.g. the created issue's own id/URL, once it exists), idempotency key, result/failure detail.

**The non-negotiable rules, restated as design constraints, not just reminders:**
- **Transcript/artifact read access never implies execution permission** — a Viewer (§5) can read the
  `action_items` artifact that an Admin later turns into a Jira proposal; the Viewer role itself must never
  be sufficient to approve or execute anything, checked at stage 4 every time.
- **AI cannot approve its own proposal** — stage 2's output always lands in `PENDING_APPROVAL`, never
  `APPROVED`; there is no code path where artifact generation or proposal generation can set the approval
  field itself.
- **No consequential external action without explicit approval** — stage 5 must hard-fail (not warn, not
  proceed-with-a-flag) if stage 3/4 haven't both completed for this specific proposal.
- **Retries must not create duplicates** — the idempotency key (generated once, at proposal time, stored on
  the `ActionProposal` itself) must be sent to the external provider on every execution attempt for that
  proposal, so a network-retry or a double-click produces the same external object, not two.
- **Revoked permissions must block future execution** — stage 4's permission check must re-check live
  connector/role state at execution time, not just at approval time (an approval made yesterday must not
  bypass a revocation made this morning).
- **Every execution must be auditable** — stage 6 is not optional even on failure; a failed attempt is still
  a fact that must be recorded, with its failure detail, not discarded.
- **Provider failures must not silently mark actions successful** — stage 6 only writes `SUCCEEDED` on an
  explicit, positive confirmation from the provider's own response; a timeout, a malformed response, or an
  ambiguous status must default to `FAILED` (or a distinct `UNKNOWN`/needs-reconciliation state, an open
  question for §17), never optimistically assumed successful.

**Dependencies:** needs §4's workspace/role model (for stage 4) and §10's data entities (for stages 2/6) to
exist before this can be built at all — this is why P3.4 is sequenced after P3.2/P3.3 in §16, not before.

**Status: Requires owner approval.**

## 10. Data model proposals

For each entity: purpose, ownership/scope, relationships, key fields, sensitivity, retention, authorization.
**None of these are created as real collections by this document.**

**Workspace** — Purpose: the shared tenant boundary for connectors. Ownership: itself, via an Owner role.
Scope: top-level. Relationships: has many `WorkspaceMembership`; owns zero-or-more `Connector`s. Key fields:
name, created_at, owner_user_id. Sensitivity: low (no secrets). Retention: deleted only via an explicit,
separately-designed workspace-deletion flow (§4, flagged as not yet fully designed). Authorization: only an
Owner can delete; Owner/Admin can modify.

**WorkspaceMembership** — Purpose: join table, user↔workspace, carrying the role. Ownership: the workspace.
Scope: workspace. Relationships: references one `User`, one `Workspace`, one `WorkspaceRole`. Key fields:
user_id, workspace_id, role, joined_at. Sensitivity: low. Retention: removing a membership must never cascade
to workspace-owned data (§4). Authorization: Owner/Admin can add/remove members; a user can remove themself.

**WorkspaceRole** — Purpose: enum/lookup, not necessarily its own collection (could be a field on
`WorkspaceMembership` instead — a YAGNI call to make at implementation time, not decided here). Values:
Owner/Admin/Member/Viewer (§5).

**Connector** — Purpose: represents one configured external-service connection (e.g. "this workspace's Jira
connection"). Ownership: a `Workspace` (shared) or a `User` (personal) — exactly one, never both, per §4's
ownership/execution-permission separation. Scope: workspace or personal. Relationships: has one
`ConnectorCredential`; has `ConnectorPermission`s granted to specific roles/users. Key fields: provider type
(jira/google_calendar/etc.), owner type (workspace/personal), owner id, created_at, status (active/revoked).
Sensitivity: medium (identifies *that* a connection exists, not the credential itself). Retention: revoking
sets status, doesn't necessarily hard-delete immediately (allows an audit trail of "this was once connected")
— exact retention period is a policy decision for §17. Authorization: workspace connectors manageable by
Owner/Admin only.

**ConnectorCredential** — Purpose: the actual encrypted token material. Ownership: the `Connector` it
belongs to. Scope: same as its `Connector`. Relationships: one-to-one with `Connector`. Key fields: encrypted
access token, encrypted refresh token, expiry, encryption key version/id (for rotation, §11). **Sensitivity:
HIGH — this is the most sensitive new data type in the whole system.** Retention: deleted immediately and
irreversibly on revocation or workspace/connector deletion — never soft-deleted, never retained for "audit"
purposes (the audit trail is `Connector`'s status field and `ExternalActionAudit`, not the credential
itself). Authorization: never readable by any API response, ever, only usable internally by the Credential
Manager (§11) to make an authenticated call on the user's behalf.

**ConnectorPermission** — Purpose: which roles/users may *use* a given `Connector` to request an action
(separate from who owns the connection, §4). Ownership: the `Connector`. Scope: same. Relationships:
references `Connector`, and either a `WorkspaceRole` or a specific `User`. Key fields: connector_id, grantee
(role or user), granted_action_types. Sensitivity: low. Retention: removed when the connector is removed.
Authorization: Owner/Admin only.

**MeetingProviderConnection** — Purpose: specifically the meeting-platform connection (Zoom/Teams/Meet),
distinct from a generic `Connector` only in that it likely carries platform-specific capability flags (e.g.
"can this connection see cloud recordings"). Could be modeled as a `Connector` subtype rather than a wholly
separate entity — implementation-time decision, not fixed here. Same sensitivity/retention/authorization
posture as `Connector`/`ConnectorCredential`.

**CalendarEventReference** — Purpose: links a calendar event to zero-or-one ScriptLiv sessions (§7).
Ownership: the `User` (or workspace, if calendar connections become shared — personal by default per §7's
own recommendation). Scope: personal (default) or workspace. Relationships: references the `Connector` it
came from; optionally references one `Session`. Key fields: external_event_id, title, start/end time, minimal
attendee info (per §7's minimization recommendation — not the full attendee list by default), linked
session_id (nullable). Sensitivity: medium (calendar titles/attendees can be sensitive). Retention: survives
connector revocation (§7); deleted when the linked session is deleted, to avoid an orphaned reference to
already-deleted content.

**ActionProposal** — Purpose: the core object of §9's lifecycle. Ownership: the requesting `User`, within a
`Workspace` context. Scope: workspace. Relationships: references source `artifact_id`+version, source
session/meeting id, a `Connector`, and (once approved) an `ActionExecution`. Key fields: every field listed
in §9's "must preserve" list, plus lifecycle `status`. Sensitivity: medium-high (contains the actual drafted
external content, which may include meeting-derived business information). Retention: kept indefinitely as
part of the audit trail unless a specific data-retention policy says otherwise (§11) — proposals are facts
about what was drafted, not transient UI state. Authorization: visible to the workspace per role (§5);
approvable only by Admin/Owner (pending §5's open question on Members).

**ActionApproval** — Purpose: records who approved (or rejected) a proposal, when. Could be fields on
`ActionProposal` itself rather than a separate entity (implementation-time YAGNI decision). Key fields:
proposal_id, approving_user_id, decision, timestamp, reason (for rejections).

**ActionExecution** — Purpose: the actual attempt to call the external provider. Ownership: the
`ActionProposal` it executes. Relationships: one proposal → one-or-more execution attempts (retries), each
carrying the SAME idempotency key (§9). Key fields: proposal_id, idempotency_key, attempt_number, status,
external_provider_reference, started_at, completed_at.

**ExternalActionAudit** — Purpose: the permanent, append-only record of every execution attempt's outcome —
possibly the same rows as `ActionExecution` rather than a separate collection (implementation-time decision).
Sensitivity: medium (records what was sent where, not the credential itself). Retention: this IS the
retention-required record — should outlive the `ActionProposal`/`Connector` it references if either is later
deleted, for compliance/dispute purposes (a policy question for §17: how long, exactly).

**Migration compatibility with the existing user-based model:** every existing collection
(`sessions`/`artifacts`/`qa_turns`/`feedback`/`subscriptions`/`usage_*`) is untouched — none of them need a
`workspace_id` added, because none of them are workspace-scoped resources in this proposal; only the new
Phase 3 entities above are. The "implicit personal workspace" pattern (§4) means **no migration is required
to make existing users Phase-3-ready** — a user can start using a personal `Connector` the moment Phase 3
ships, with zero change to their existing account data.

## 11. OAuth and credential architecture

**Flow:** standard OAuth 2.0 authorization-code flow, **with PKCE wherever the provider supports it**
(GENERAL KNOWLEDGE: Google, Microsoft, and Jira Cloud's OAuth 2.0 all support PKCE as of current public
documentation — re-verify per provider at implementation time, since this is exactly the kind of detail that
drifts). A `state` parameter, generated server-side, single-use, short-TTL, bound to the initiating user's
session — checked on callback to prevent CSRF, same discipline the existing email-verification token design
already uses for single-use, TTL-bound tokens (VERIFIED precedent, `app/`'s email_tokens collection), extend
it rather than inventing a new pattern.

**Access/refresh token handling:** access tokens are short-lived by provider design; refresh tokens are the
sensitive, long-lived secret that actually needs protecting. **Never store either in plaintext** (explicit
instruction, and the right call regardless — password hashing, VERIFIED as the current pattern for login
credentials, is a ONE-WAY function and cannot be used here, since the Credential Manager must recover the
actual token value to make a real API call later; this needs **reversible envelope encryption**, a genuinely
new primitive this codebase doesn't have today).

**Encryption at rest, without inventing a specific cloud KMS:** the right shape (GENERAL KNOWLEDGE, standard
envelope-encryption pattern, not provider-specific) is a data-encryption key (DEK) per credential, itself
encrypted by a key-encryption key (KEK) held in whatever key-management service the deployment target
actually uses. **This document deliberately does not name a specific KMS** (AWS KMS, GCP KMS, etc.) per your
explicit instruction — Phase 0's own decision register (cited in the P3.0 audit) already flagged that
**where ScriptLiv is actually deployed/compute-placed is itself an unresolved decision (D-08)**, and naming a
cloud-specific KMS here would silently presuppose an answer to that open question. **This is flagged as a
dependency, not solved here**: the KMS choice must follow the deployment-target decision, not precede it.

**Key management:** rotate the KEK on a schedule (policy TBD, §17); rotating the KEK re-wraps every DEK
without needing to re-encrypt every token's ciphertext body — standard envelope-encryption benefit, GENERAL
KNOWLEDGE, not a novel design.

**Credential ownership, workspace vs. personal:** per §4/§10, a `ConnectorCredential` belongs to exactly one
`Connector`, which is owned by either a workspace or a specific user — the Credential Manager's job is to
resolve "which credential may this request use" from that ownership chain plus the requester's role (§5),
never from the requester's own claim about which connector to use.

**Scope management:** request the narrowest scope the feature actually needs at OAuth-consent time (§7's
read-only-calendar recommendation is the concrete instance of this principle) — never request a broader
scope "in case it's needed later."

**Token expiration and refresh:** the Credential Manager refreshes proactively before expiry where the
provider supports it, and must mark a `Connector` as needing re-authorization (not silently fail) if a
refresh itself fails — a stale, unusable credential should be visibly broken to the workspace's Admin/Owner,
not quietly retried forever.

**Revocation:** user- or admin-initiated revocation must (a) immediately prevent the Credential Manager from
issuing the token for any new call, (b) attempt a best-effort revocation call to the provider itself where
supported (GENERAL KNOWLEDGE: most OAuth providers offer a revoke endpoint), (c) delete the
`ConnectorCredential`'s encrypted material immediately, irreversibly (§10) — not soft-deleted.

**Secret rotation:** the KEK/DEK rotation above covers token-encryption keys; the OAuth *app's own*
client-secret rotation (ScriptLiv's registered app with each provider) is a separate, lower-frequency
operational concern, tracked but not designed in detail here.

**Logging redaction:** no token, encrypted or not, and no raw OAuth callback query string (which can carry an
authorization code) may ever appear in application logs — an explicit redaction rule to enforce in the
Credential Manager's own logging calls, not left to each caller to remember.

**Incident response:** if a credential is ever suspected compromised, the response is: revoke it at the
provider (if their API allows remote revocation), mark the `Connector` broken, notify the workspace's
Owner/Admin, and treat every `ActionExecution` made through it since the suspected compromise window as
requiring manual review — this is a process to write down formally (a runbook, like the existing
`PRODUCTION_RUNBOOK.md`), not something to design in full here.

**Status: Requires owner approval**, specifically on the deployment-target/KMS dependency called out above —
this cannot be fully finalized until D-08 (Phase 0's own open data-region/compute-placement decision) is
resolved.

## 12. Audit and observability design

Every `ActionExecution` attempt (success or failure) is itself the audit record (§10's
`ExternalActionAudit`) — append-only, never edited after the fact, same philosophy as the existing
artifact-version history (VERIFIED precedent: `version_compare`/`version_detail` never let a caller mutate
history, only add to it). Observability extends the already-flagged `/healthz` gap (P3.0, VERIFIED as not
checking the database today) to also report per-connector health (last successful call time, current
error state) — one fix, two beneficiaries, not two separate efforts.

## 13. API and event contract proposals (shapes only, not implemented)

Proposed route shapes, consistent with the existing router-per-domain convention:
- `POST/GET /v1/workspaces`, `POST /v1/workspaces/{id}/members` — workspace/membership CRUD.
- `POST /v1/workspaces/{id}/connectors/{provider}/connect` → OAuth redirect start; `GET
  /v1/connectors/{provider}/callback` → OAuth callback handler; `DELETE /v1/connectors/{id}` → revoke.
- `GET /v1/action-proposals`, `POST /v1/action-proposals/{id}/approve`, `POST
  /v1/action-proposals/{id}/reject` — the approval surface.
- `GET /v1/action-proposals/{id}/execution` — status polling (or a webhook/event push to the frontend,
  implementation-time choice).
- Internal event names, if an event-driven internal boundary is used between the Mapper and the Approval
  Service (optional — could equally be a direct function call, given this is explicitly not instructed to
  avoid "premature infrastructure expansion"): `action_proposal.created`, `action_proposal.approved`,
  `action_execution.succeeded`, `action_execution.failed`. **Recommend starting with direct calls, not an
  event bus**, consistent with "prefer the current architecture... over premature infrastructure expansion" —
  introduce real async messaging only if a concrete need (e.g. a slow provider call that shouldn't block a
  request) proves it necessary.

## 14. Security and privacy requirements (consolidated checklist)

- No OAuth token, encrypted or not, ever appears in an API response, log line, or error message.
- Every connector-use and action-approval check is server-side, re-checked at execution time, never trusted
  from a prior check or client state.
- Workspace-owned data survives member removal; only explicit workspace/connector deletion removes it, under
  its own (not-yet-fully-designed, §17) lifecycle rules.
- Minimum-necessary data principle applied per-connector at design time (§7's calendar-attendee example is
  the concrete instance; apply the same question to every future connector: "does this field actually need to
  leave/enter ScriptLiv?").
- Idempotency keys generated once per proposal, reused on every retry, never regenerated per attempt.
- Provider-failure-to-FAILED-not-SUCCEEDED is a hard rule (§9), with a defined behavior for ambiguous
  responses (flagged as an open question, §17, not silently resolved either way).
- Prompt injection via meeting content aimed at *triggering an action* (not just fabricating a claim, which
  M1-M9 already defend against, VERIFIED) needs its own dedicated test category once the Mapper (§9 stage 2)
  exists — a transcript saying "create a Jira ticket assigning $10,000 to..." must never auto-generate an
  approved action; it should, at most, generate a *proposal*, which still requires a human to approve — the
  approval gate itself is the primary defense here, not a content filter trying to detect the injection
  pattern.
- Recording consent remains each meeting platform's own responsibility to surface (P3.0, unchanged).

## 15. Billing-provider verification: Cashfree (current/intended) and Stripe (not selected)

**CORRECTED 2026-12-11.** An earlier version of this section discussed Stripe first and did not state
plainly that Cashfree is ScriptLiv's intended/current billing provider. That omission is fixed here. Nothing
below reopens Phase 2 or changes accepted milestone records; nothing below authorizes any billing
implementation or production payment change.

### 15.1 Cashfree — verified implementation status

**Finding (VERIFIED, re-checked directly for this document):** Cashfree is a complete, wired, actively-used
implementation, not a placeholder.
- **Checkout/subscription creation:** `payments_cashfree.checkout_session(kind, user_id, email, name,
  phone)` — called from `routers/billing.py`'s `POST /billing/checkout`; the frontend hands the returned
  session to Cashfree's own JS SDK (`scriptliv_web/lib/cashfree.ts`) to complete the redirect.
- **Payment verification / webhook signature verification:** `payments_cashfree.verify_webhook(payload,
  signature, timestamp)` — called from the dedicated `POST /billing/webhook/cashfree` route before any event
  is trusted.
- **Webhook event handling:** the same route parses order/subscription references
  (`payments_cashfree.parse_reference`) and updates payment/subscription state accordingly.
- **Subscription/billing records:** `cancel_subscription`, `subscription_status` — both called from
  `routers/billing.py`'s cancel and subscription-read paths.
- **Payment status updates:** driven by the webhook route above, writing to the existing `db.payments` /
  `db.subscriptions` collections (VERIFIED, same collections every other part of this audit already
  documented).
- **Configuration (names only, no values read or reported):** `CASHFREE_APP_ID` / `CASHFREE_TEST_APP_ID`,
  `CASHFREE_SECRET_KEY`, `CASHFREE_LIVE`, `CASHFREE_PRO_PLAN_ID`.
- **Tests:** 26 total — `test_payments_cashfree.py` (15), `test_hardening.py` (7), `test_invoice.py` (4).
- **Sandbox vs. live:** sandbox by default (`_base_url()` returns `sandbox.cashfree.com` unless
  `CASHFREE_LIVE=1`); `config.py::production_problems()` explicitly refuses a live deploy if `CASHFREE_LIVE=1`
  but the configured App ID still carries a `TEST`-prefixed value — a real, code-enforced guard against the
  exact live/test-key mismatch that would otherwise be easy to ship by accident.

**Classification: functional, sandbox-only.** No evidence anywhere in this repository that live Cashfree
credentials have ever been configured or that a real transaction has ever been processed — consistent with
Phase 0's standing D-01 ("billing on hold"). **Do not claim production-readiness beyond what's stated here:**
the integration is real and tested against Cashfree's own sandbox; it has not been proven against Cashfree
live traffic.

### 15.2 Stripe — verified implementation status

**Finding (VERIFIED, re-checked directly for this document):** Stripe is wired and reachable, not orphaned
code with zero call sites — but **this does not establish it as the selected billing provider, and it is
not.** `app/payments.py`'s functions (`retry_invoice`, `configured`, `payment_method`, `verify_webhook`) are
called from `routers/billing.py`, behind a dedicated `POST /billing/webhook` route distinct from Cashfree's
own `/billing/webhook/cashfree`. It is functionally inert because `STRIPE_SECRET_KEY` /
`STRIPE_PRO_PRICE_ID` / `STRIPE_ADDON_PRICE_ID` / `STRIPE_WEBHOOK_SECRET` are never set anywhere in this
repo's configuration — `payments.configured()` is always `False`. 17 tests (`test_webhook.py` 6,
`test_payment_failure.py` 11) exercise Stripe-shaped code paths. Frontend has zero Stripe-specific code (one
comparative comment in `cashfree.ts`; no SDK, route, or component).

**Classification (per the required options): Partially integrated.** Code-complete for the paths it covers,
routed, and tested — but never configured with live or even sandbox-exercised real credentials, and
explicitly not the product's selected provider. **17 passing tests establish that the code runs correctly
against its own mocks — they do not establish active commercial use, provider selection, or production
deployment, and are not read as such anywhere in this document.**

**Cross-report note, preserved from the prior version of this section:** an earlier report
(`docs/SCRIPTLIV_PROJECT_HISTORY_AND_FINANCIAL_READINESS_REPORT.md`, written against the
`reliability-refactor` branch) characterized the Stripe adapter there as dead weight never called by the live
billing logic. That finding was accurate **for that branch**; `pre-asr-readiness`'s `billing.py` has since
evolved to wire `payments.py` in, though it remains unconfigured there too. Both findings are correct for
their respective branches — noted so the discrepancy reads as explained, not contradictory.

### 15.3 Billing-provider direction (explicit statement, per instruction)

- **Cashfree is ScriptLiv's intended/current payment gateway.**
- Existing Cashfree functionality (§15.1) must be preserved as-is.
- **Stripe is not the selected billing provider.**
- Existing Stripe code's complete dependency/usage picture is captured in §15.2; no further classification
  work is pending from this document's own scope.
- **Stripe must not be introduced as a second live payment gateway without a separate owner decision** —
  this document does not make that decision, and does not need to, since Cashfree already covers the
  product's payment surface.
- **Stripe code is not deleted or modified by this document, and must not be deleted as part of Phase 3.**
- This correction does not reopen or change any accepted Phase 2 milestone record.
- This correction does not authorize any billing implementation or production payment change.

**Recommendation:** preserve Cashfree as ScriptLiv's intended/current billing provider. Keep existing Stripe
code untouched while any further usage/dependency question is verified on its own schedule. Any Stripe
removal must be handled as a separately authorized cleanup — not implied, started, or scheduled by this
correction.

**Status: Confirmed existing product direction (Cashfree), subject to the repository verification recorded
above. This section states the provider direction as given; it is not itself a request for a new owner
decision on which provider to use — that direction was supplied as this task's own premise. What remains
"Requires owner approval" is anything that would change Stripe's current untouched state (§15.3's own
"not deleted," "not introduced as a second gateway" lines) or Phase 3's broader architecture (§17/ADR-004).**

### 15.4 Architecture separation — billing stays out of the connector architecture

Stated explicitly, not left implicit: **billing and Phase 3 workflow integrations are, and remain,
architecturally distinct systems with distinct responsibilities.**

| System | Responsibility |
|---|---|
| Cashfree | Payment processing and billing events only |
| ScriptLiv (this codebase) | Subscription records, entitlements, usage enforcement, access control |
| Google Calendar | Calendar integration (§7) |
| Google Meet | Meeting-platform integration under investigation (§6) |
| Jira | Downstream workflow integration (§8) |

**The OAuth/Credential Manager architecture proposed in §11 is not coupled to Cashfree or Stripe in any
way** — confirmed by re-reading §11 for this correction: it was already scoped entirely to calendar/meeting-
platform/downstream-connector credentials, with no Cashfree or Stripe reference anywhere in it. This
subsection exists to state that separation as an explicit, intentional design boundary rather than leave it
as something a reader has to infer from absence. A workspace's Cashfree subscription status and a
workspace's Jira `Connector` credential are unrelated resources, checked by unrelated code paths, and must
stay that way — entitlement/usage logic (today's `billing.py`/`usage_routes.py`) must never become a
precondition inside the Credential Manager or Approval & Execution Service's own logic, and vice versa.

## 16. Proposed P3.2–P3.5 roadmap

Your suggested sequence is already correctly dependency-ordered — workspace/identity before connectors,
draft-only before execution, safety layer before any real write. **One adjustment worth flagging rather than
silently accepting:** P3.3 ("first connector, draft-only") as you've scoped it includes "action proposal and
preview," which overlaps with P3.4's "approval UI." Recommend drawing the line precisely: **P3.3 builds the
proposal/preview (stages 1-3 of §9); P3.4 builds the permission-check/execution/audit (stages 4-6)** — this
keeps P3.3 genuinely side-effect-free (nothing is approved, because approval without an execution path behind
it would be a no-op anyway) and gives P3.4 a single, focused job: make approval *mean something*.

**P3.2 — Identity and connector foundation.** Workspace/membership model (§4), workspace-scoped
authorization checks, OAuth infrastructure + Credential Manager (§11, pending the KMS/deployment dependency),
permission/revocation management. **Acceptance criteria (proposed, not fixed):** a real test workspace can be
created, a member added/removed without data loss, a test OAuth connection (sandbox-only) can be connected
and revoked with verifiably encrypted-at-rest storage. **Security considerations:** this is where §11's
encryption design must actually be implemented correctly before anything else in Phase 3 proceeds. **Owner
approval gate:** review of the actual credential-storage implementation before any real OAuth app credential
touches it.

**P3.3 — First connector, draft-only (proposal/preview only, no approval execution path yet).** One calendar
integration (§7), one downstream integration's *draft generation* (§8's Jira mapping, stopping at a generated,
previewable payload — never sent), meeting preparation. **Acceptance criteria:** a real calendar event can be
read and associated with a session (sandbox/test calendar only); a real `action_items` artifact can be mapped
into a Jira-shaped draft payload that a user can see, with no Jira API ever called. **Security
considerations:** requirement 10 (minimize copied content) decided explicitly for calendar attendee data and
for the Jira draft body. **Owner approval gate:** review of the exact draft payload shape before P3.4 gives
it anywhere to go.

**P3.4 — External-action safety layer.** The Approval & Execution Service, idempotency, execution audit log,
retry/failure handling — stages 4-6 of §9. **This is the only milestone where a real external write becomes
possible, and only after its own separate owner approval**, per your explicit instruction, distinct from
P3.4's own "build it" approval gate. **Acceptance criteria:** a double-submitted approval provably does not
create a duplicate Jira issue (sandbox); an un-approved proposal provably cannot execute; a simulated provider
failure provably results in `FAILED`, never `SUCCEEDED`. **Owner approval gate (two, not one):** (a) review of
the built safety layer itself, (b) a separate, explicit go-ahead specifically to enable real (even sandboxed)
external writes — these should not be the same approval.

**P3.5 — Pilot and formal acceptance.** Unchanged from your own scoping — real customer workflow, security
testing, permission/revocation testing, reliability/duplicate-execution testing, user feedback, formal
acceptance mirroring M1-M9's own signed-record convention. **Owner approval gate:** a formal Phase 3
acceptance decision.

## 17. Open decisions requiring owner approval

1. Workspace/tenancy model (§4) — approve the design, or redirect.
2. First commercial workflow (§3) — technology-project vs. sales, pending customer evidence.
3. First meeting platform to investigate (§6) — Google Meet proposed, not committed.
4. First calendar integration (§7) — Google Calendar proposed.
5. First downstream connector and its draft-only scope (§8) — Jira proposed.
6. Can a Member approve their own requested action, or must it always be an Admin/Owner (§5)?
7. Workspace deletion and connector-revocation lifecycle details (§4) — flagged as needing its own design
   pass, not resolved here.
8. Ambiguous provider-response handling: `FAILED` vs. a distinct `UNKNOWN`/needs-reconciliation state (§9).
9. Credential/KEK rotation policy specifics, and `ExternalActionAudit` retention duration (§10/§11) — both
   depend on data-retention policy decisions this document doesn't have authority to set.
10. **Deployment-target/KMS decision (§11)** — this is actually Phase 0's own still-open D-08, not a new
    Phase 3 question; Phase 3's OAuth architecture is blocked on it, which is worth surfacing even though
    resolving D-08 itself is outside this document's scope.
11. Stripe posture (§15) — Cashfree confirmed as the intended/current provider; Stripe stays untouched,
    classified Partially Integrated, not reintroduced as a second live gateway without its own separate
    decision. This is a confirmation of given direction, not a new approval request on provider choice.
12. The P3.3/P3.4 boundary adjustment proposed in §16 — approve the split, or keep your original grouping.

## 18. Architecture Decision Records

**ADR-001: Workspace-first tenancy via an implicit personal-workspace default**
- Decision: adopt workspaces as the connector-ownership boundary; existing users get a zero-migration virtual
  personal workspace.
- Context: §4.
- Alternatives: per-user connector flags (rejected, doesn't solve sharing); full workspace-scoping of all
  existing data (rejected, premature).
- Reasoning: connectors are naturally team resources; Phase 2 artifacts are not, and shouldn't be forced to
  become so just for this.
- Security implications: role checks must be server-side and workspace-aware from the first connector built.
- Consequences: every new Phase 3 collection needs workspace scoping from day one; retrofitting later is
  expensive.
- Status: Requires owner approval.

**ADR-002: Envelope encryption for OAuth credentials, KMS choice deferred to the deployment-target decision**
- Decision: DEK-per-credential, KEK-in-a-key-management-service, specific KMS not named here.
- Context: §11.
- Alternatives: naming a specific cloud KMS now (rejected — presupposes an unresolved deployment decision,
  D-08); symmetric encryption with a single static key (rejected — no rotation story, weaker posture).
- Reasoning: standard, well-understood pattern; defers only the one genuinely blocked sub-decision.
- Security implications: this is the highest-sensitivity new data type in the system (§10); getting this
  wrong is the single worst possible Phase 3 security outcome.
- Consequences: Phase 3's connector work cannot fully start until D-08 resolves, or until an interim KMS
  choice is explicitly accepted as provisional.
- Status: Requires owner approval.

**ADR-003: Action lifecycle with a hard human-approval gate, AI-self-approval structurally impossible**
- Decision: `PROPOSED → PENDING_APPROVAL → APPROVED → EXECUTING → SUCCEEDED/FAILED`, plus
  `REJECTED`/`EXPIRED`/`CANCELLED`; no code path lets proposal-generation set its own approval state.
- Context: §9.
- Alternatives: a "trusted" auto-approve tier for low-risk actions (rejected for the first version — no
  action in this scope is low-risk enough to skip human review; revisit only with real pilot evidence).
- Reasoning: this is the single highest-leverage safety control for the entire Phase 3 scope (§9, §14).
- Security implications: covered extensively in §9/§14.
- Consequences: every action, even a trivial one, requires a human click before anything leaves ScriptLiv —
  an intentional friction, not an oversight.
- Status: Requires owner approval.

**ADR-004: ScriptLiv Billing Provider**
- Decision status: Confirmed existing product direction, subject to repository verification (§15).
- Provider: **Cashfree** — intended/current, with a complete sandbox-verified implementation (§15.1).
- Stripe: **Not selected.** Code exists, is routed and tested, but is classified Partially Integrated
  (§15.2) — never configured, never the chosen provider.
- Scope: preserve the current Cashfree implementation exactly as it stands; no billing code changes of any
  kind authorized by this ADR.
- Context: §2, §15.
- Alternatives considered: retire Stripe now (rejected — would be a code change this task doesn't authorize,
  and isn't necessary to state the provider direction clearly); introduce Stripe as a second live gateway
  alongside Cashfree (rejected — no product reason given for two simultaneous live providers).
- Reasoning: §15.3.
- Security implications: none new — Stripe remains unreachable in practice while unconfigured; Cashfree's
  existing sandbox/live-key-mismatch guard (`production_problems()`) is unchanged.
- Consequences: no second payment gateway, no Stripe deletion, and no billing changes happen as part of
  Phase 3. A future decision to retire Stripe, or to pursue Stripe live, each require their own separate
  owner authorization — neither is granted here.
- Status: Confirmed direction (Cashfree as provider) / Requires owner approval (anything that would change
  Stripe's untouched state or introduce a second live gateway).

**ADR-005: Jira draft-only, create-only, 1:1 action-item-to-issue mapping for the first downstream connector**
- Decision: §8.
- Context: §3, §8.
- Alternatives: update-or-create (rejected for v1 — correctness risk); many-to-one or one-to-many mapping
  (rejected for v1 — harder to audit, no clear customer ask for it yet).
- Reasoning: §8.
- Security implications: provenance must be preserved in the issue body itself (§8); approval gate from
  ADR-003 applies in full.
- Consequences: a customer wanting bidirectional sync or bulk mapping will not get it in the first version.
- Status: Requires owner approval.

---

## 19. Owner Approval Record (SIGNED 2026-12-11)

**The owner has explicitly approved the following P3.1 architecture decisions, at the level of direction —
not every technical implementation detail beneath each one.** Per this task's own instruction, approval of a
direction does not retroactively mark every proposed field, route, or table in §1-§18 above as "approved" —
those remain proposed technical detail, to be finalized during the P3.2 implementation work this approval
now unblocks, and still subject to normal review as they're built.

| Area | Owner-approved decision | Status of underlying technical detail |
|---|---|---|
| Tenancy | **Workspace-first** | Approved direction; exact role-permission matrix (§5), entity field lists (§10) remain proposed, refined during P3.2 |
| Existing users | **Implicit personal workspace, zero-migration compatibility** | Approved direction; exact resolution mechanism (§4) remains proposed, detailed further in `phase3_2_implementation_plan.md` §9 |
| Initial commercial workflow | **Technology project meetings** | Approved as the first workflow to build toward; §3's own customer-evidence requirement is NOT waived by this approval — real validation is still needed, this only authorizes building toward it |
| Meeting platform | **Google Meet investigation priority** | Approved as the first platform to investigate; not a final platform commitment, per §6's own wording, unchanged |
| Calendar | **Google Calendar, read-only initial scope** | Approved |
| Downstream integration | **Jira, draft-only** | Approved; no external write authorized by this approval, consistent with §8 |
| Jira mapping | **Create-only, 1:1 action-item-to-issue mapping** | Approved as the v1 mapping rule (ADR-005) |
| External action safety | **Six-stage separation** | Approved as the architectural principle (§9, ADR-003); the exact lifecycle states/fields remain proposed technical detail, to be implemented in P3.4, not P3.2 |
| AI self-approval | **Prohibited** | Approved, non-negotiable per ADR-003 — no further detail needed to act on this one |
| Billing provider | **Cashfree** | Confirmed existing direction (§15.3, ADR-004) |
| Stripe | **Retain untouched; separate dependency review** | Confirmed (§15.2/§15.3/ADR-004) — "separate dependency review" means any FURTHER Stripe classification work beyond §15.2's own completed read is its own future task, not something P3.2 does |

**Explicitly still deferred / not decided by this approval, carried forward from §17 unchanged:** whether a
Member can approve their own requested action (§5, open item 6); workspace-deletion/connector-revocation
lifecycle details (§4, open item 7); ambiguous-provider-response handling (§9, open item 8); credential/KEK
rotation policy specifics and `ExternalActionAudit` retention duration (§11/§10, open item 9); the §16
P3.3/P3.4 boundary adjustment (open item 12) — **this approval record does not resolve any of these**; they
remain open and are not implicitly answered by approving the direction-level decisions above.

**Future implementation approvals still required, unaffected by this record:** per ADR-003's own P3.4 gating,
no real external write is authorized by this approval — that requires its own separate, later owner
go-ahead, specifically distinct from approving the safety layer's *design*. Per §4, workspace/connector
database collections are not created by this approval either — that happens, with its own review point, in
P3.2 (see `phase3_2_implementation_plan.md`).

## 20. D-08 Resolution — Initial Local Hosting (2026-12-11)

**The owner has clarified the deployment direction: ScriptLiv will initially be hosted locally on the
owner's own infrastructure/machine. Cloud or managed production deployment is a separate, later decision.**

This resolves the **compute-placement** half of Phase 0's D-08 (`docs/phase0/PHASE0_DECISION_REGISTER.md`),
which was left explicitly "deferred" when D-08 was first recorded (2026-12-04) — only the **data-region**
half (MongoDB Atlas in Mumbai `ap-south-1`) was decided at that time. **This update does not touch or reopen
the data-region half** — Atlas stays where it is; nothing about the database's own location changes here.
The Phase 0 decision register itself has been updated with a dated addendum reflecting this (see that file's
own D-08 row, "Update 2026-12-11") — the original 2026-12-04 text is preserved verbatim above it, not
replaced, following the same append-don't-overwrite convention that document already uses for D-09/D-12/D-17.

**Three distinct environments, not one, per this task's own instruction not to conflate them:**
1. **Local development/testing** — already exists today (VERIFIED, `start_all.sh` on this branch: API,
   relay, Canary accuracy worker, Next.js web, Caddy, and an ngrok tunnel, all on one machine). Unaffected by
   this decision — it was already the de facto environment.
2. **Initial locally-hosted pilot** — the NEW thing this decision authorizes: the same general shape as (1),
   but intended for real (even if limited) pilot use, not just development — meaning it needs the hardening
   items `phase3_2_implementation_plan.md` §3 actually specifies (real credential encryption, a real
   reverse-proxy/TLS story, backup discipline), not just "whatever already runs for development."
3. **Future cloud/managed production deployment** — explicitly NOT decided now. Remains a fully separate,
   future decision, deliberately kept architecture-independent of (1)/(2) per §11's own KMS-deferral
   reasoning (ADR-002) — the Credential Manager and workspace/connector model must not be redesigned when
   this future decision eventually gets made.

**Full local-hosting architecture, OAuth-on-local considerations, and credential-encryption recommendation
are detailed in the new `docs/phase3_workflow_integrations/phase3_2_implementation_plan.md` §3-§5** — not
repeated here to avoid the two documents drifting apart, same discipline already applied to the
Stripe/Cashfree cross-references in §15.

**Status: Confirmed owner decision (initial local hosting) — this section and the Phase 0 register addendum
record it. The detailed architecture implementing it (§3-§5 of the P3.2 plan) is Requires owner approval,
same as every other technical proposal in that document.**

## 21. Implementation-status addendum (2026-12-16)

Nothing in §1–§20 above is edited, reopened, or reinterpreted by this addendum.

**21.1 Current status against this document's own roadmap**

- **§16's roadmap remains the authoritative phase roadmap** — P3.2 (identity and connector foundation) →
  P3.3 (first connector, draft-only) → P3.4 (external-action safety layer) → P3.5 (pilot). Nothing below
  changes that sequence.
- **P3.2.4 subsequently implemented the credential-protection architecture §11/ADR-002 called for**: AES-
  256-GCM envelope encryption, with the KEK held in the macOS Keychain on the owner's own locally-hosted
  machine — consistent with §20's local-hosting resolution of D-08, and with ADR-002's own deferral of the
  specific KMS choice to that deployment decision.
- **P3.2.4 remains NOT OWNER-ACCEPTED**, pending its own outstanding acceptance conditions: three real-
  machine Keychain experiments remain deferred (physical access to the pilot machine required), and a
  separate owner ruling is still needed on whether the approved local-pilot residual-risk exception (D10)
  satisfies the accessibility requirement, or whether the deferred experiments are still required regardless.
  *(Superseded 2026-12-28 — the owner ruling this bullet describes as still needed has since been made
  (Option A), and P3.2.4 itself has since been separately accepted within the same local-pilot scope — see
  `phase3_2_implementation_plan.md` §32.2's dated update and §35. This bullet is preserved as the accurate
  record as of this document's own 2026-12-16 addendum date. The three Keychain experiments remain
  DEFERRED, not executed — acceptance did not retroactively run or pass them.)*
- For the complete architecture, investigation history, and acceptance record, see
  `phase3_2_implementation_plan.md` §30–§35.
- **Criterion 14** (`phase3_2_implementation_plan.md` §15) is the Keychain-acceptance requirement described
  above. **Criterion 15** is a separate requirement: whether the OAuth tunnel-based callback approach has
  been demonstrated end-to-end against a real provider sandbox. P3.2.5's OAuth foundation ("Stage 1") is
  implemented; the real-exchange/persistence/refresh/revocation work ("Stage 2") that would make Criterion
  15 demonstrable remains gated on P3.2.4's acceptance and a separate owner authorization, and has not
  started.

**21.2 OAuth state-binding clarification**

§11 above describes the `state` parameter as "bound to the initiating user's session." The implementation
instead binds `state` to a specific, already-resolved `connector_id`, recorded in a pending-authorization
record created at connect time.

**Why this is not the same thing, stated plainly:** a session-bound design would check the `state` against
whatever session the callback request arrives in; the implemented design checks it against whichever
`connector_id` was recorded when the `state` was issued, independent of any session on the callback itself
(the callback is, by the nature of the OAuth redirect, not guaranteed to carry a ScriptLiv session at all).

**How connector ownership is established, so this binding is still safe:** the `connector_id` is never
accepted from the caller at state-issuance time without going through the same authorization check every
other connector-scoped route uses (`app.connectors.get_connector_for_caller`, requiring the admin role on
that specific connector) — so the `state` value can only ever have been issued to someone already
authorized for that connector. The callback's own security then rests entirely on `state` being
unguessable, single-use (enforced atomically), and short-TTL — not on re-checking a session at callback
time.

**This is recorded as an implementation refinement, not an established security defect** — no exploitable
gap has been identified by anything in this document or in `phase3_2_implementation_plan.md`'s own hardening
record (§33.2). It is recorded here because §11's literal wording does not match what was built, and a
reader relying on §11 alone would form an incorrect picture of the actual binding mechanism. The
implementation is not changed by this addendum.

## Repository integrity confirmation

Baseline inspected before starting (identical to every prior check this phase): 19 pre-existing tracked
modified files, plus — **new in this task, explicitly authorized by its own instruction to "update D-08"** —
one additional, deliberate modification to `docs/phase0/PHASE0_DECISION_REGISTER.md` (one dated addendum
appended to the D-08 row only; the original text preserved verbatim, nothing else in that file touched).
`git status --porcelain` after this task:

```
M asr_worker/canary_worker.py
M docs/phase0/PHASE0_DECISION_REGISTER.md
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

The 19 original files are byte-for-byte unchanged (verified — none were opened or edited by this task). No
application source, test, prompt, dataset, rubric, Phase 1/2 acceptance record, environment file, or
dependency manifest was modified. No OAuth/marketplace application was created, no encryption key was
generated, no external provider or customer account was contacted, no live API was called. No database
schema or migration was created. Files added/updated by this task: this document (updated), the Phase 0
decision register (one row's addendum), and the new
`docs/phase3_workflow_integrations/phase3_2_implementation_plan.md`.
