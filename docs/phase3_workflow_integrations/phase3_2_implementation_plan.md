# ScriptLiv Phase 3.2 — Workspace Identity & Connector Foundation: Implementation Plan

**Status (updated 2026-12-29 — this is the authoritative, current P3.2 milestone status; §13's own
mid-document acceptance records below are preserved, unedited, dated historical entries, not superseded
by this update): P3.2.1 IMPLEMENTED AND ACCEPTED (signed 2026-12-11). P3.2.2 IMPLEMENTED AND ACCEPTED
(signed 2026-12-11/12, remediated for Owner-only Admin grant/removal). P3.2.3 IMPLEMENTED AND ACCEPTED
(signed 2026-12-12). P3.2.4 — Credential Encryption and Local KEK Storage — ACCEPTED, 2026-12-28, within
the bounded local-pilot scope (§35). P3.2.5 Stage 2 — Jira Cloud OAuth 2.0 (3LO) sandbox — ACCEPTED,
2026-12-29 (`P3_2_5_STAGE_2_OWNER_DECISION_RECORD.md` §8), with three residual limitations explicitly
recorded as accepted risk, not resolved. P3.2.6 — Security Hardening and Regression Testing — **ACCEPTED,
2026-12-29** (`P3_2_6_CLOSING_REPORT.md` §10).

**P3.2 — FORMALLY CLOSED, 2026-12-29**, per §13's own stated milestone gate ("the formal P3.2 acceptance
decision... is the gate that actually closes P3.2 and authorizes starting P3.3"). **P3.3 — NOT STARTED —
ready for separate scope and implementation authorization; this closure does not itself begin, scope, or
authorize any P3.3 work, and does not establish production readiness.** Every residual limitation recorded
against P3.2.4 (Criterion 14, local-pilot-scope-only, not a technical verification; the three deferred D9
physical-machine tests) and P3.2.5 Stage 2 (provider-side revocation unconfirmed; real-call refresh-token
rotation unconfirmed; not every security-matrix failure mode exercised against the real sandbox) remains
exactly as originally recorded — this closure does not remove, weaken, or relabel any of them.

This document plans the work P3.1's owner approval (`phase3_1_architecture_and_decisions.md` §19)
unblocked. Every recommendation below carries its own status — none are self-approving.

**Labels:** VERIFIED (read directly from this repo's current code/config, this branch), GENERAL KNOWLEDGE
(publicly documented behavior, not verified via a live call), HYPOTHESIS (requires validation), OPEN
QUESTION (genuinely unknown, not guessed).

---

## 1. Executive summary

P3.2 builds the one thing every later Phase 3 milestone depends on: a workspace/membership model that
existing single-user accounts fall into with zero migration, plus the credential foundation (OAuth +
encryption) that every future connector will use. **Nothing in P3.2 creates a database collection, writes a
line of application code, or touches a credential — this document plans that work for a separately-approved
build phase.** The owner's local-hosting decision (§19/§20 of the architecture document) changes one thing
materially from a cloud-first plan: credential encryption cannot assume a managed KMS exists, and OAuth
callbacks cannot assume a public, internet-reachable URL exists by default — both are addressed in §4/§5
below with real alternatives, not deferred as afterthoughts.

**Updated 2026-12-11: the pilot hosting target is now confirmed** (Mac mini, Apple M4, 16GB, macOS 26.7.1 —
§3), which resolves §5's KEK-mechanism choice to macOS Keychain Services. **This does not resolve the OAuth
tunnel-approval question (§4)** — hardware confirmation and the tunnel-approach decision are independent;
the tunnel approach remains open, carried forward unchanged.

## 2. Approved architecture baseline (carried from P3.1 §19, not re-decided here)

Workspace-first tenancy, implicit personal workspace for existing users, four roles (Owner/Admin/Member/
Viewer), connector ownership separate from execution permission, the six-stage action-safety separation,
Cashfree as billing provider with Stripe untouched, Google Meet as the meeting platform to investigate first,
Google Calendar read-only, Jira draft-only/create-only/1:1 mapping. **This plan does not reopen any of
these** — it designs the P3.2-scoped subset (workspace + connector foundation) in enough detail to build.

## 3. Local deployment architecture

**Confirmed pilot-hosting target (2026-12-11, owner-confirmed, VERIFIED by direct measurement on the machine
itself — not inferred, not carried over from assuming the build environment matches the pilot):**

| Property | Value |
|---|---|
| Machine | Mac mini (model `Mac16,10`) |
| OS | macOS 26.7.1, build 25G241 |
| Kernel | Darwin 25.6.0, ARM64 |
| CPU | Apple M4, 10 cores (10 physical, 10 logical — no hyperthreading on Apple Silicon) |
| GPU | Apple M4 integrated, 10 cores, Metal 4 |
| RAM | 16 GB |
| Disk | 228 GiB APFS container total; container-level free space **not yet measured** — see the resource-validation checklist below |

This resolves the §3/§5 "actual pilot machine's OS/hardware is unknown" open question from the prior version
of this document — it is now known, and this document is updated throughout to stop describing it as
unknown.

**What exists today (VERIFIED, this branch, `start_all.sh`):** API (FastAPI, port 8790), relay (port 8772-
class, whisper.cpp/Parakeet), a Canary accuracy worker (port 8781-class, separate Python venv), Next.js web
(port 3100), Caddy in front, an ngrok tunnel (`ouch-devouring-unhelpful.ngrok-free.dev`) for external
reachability — already running on a Mac, consistent with the now-confirmed pilot target (`start_all.sh`'s own
Homebrew paths were already a strong signal of this, now directly confirmed rather than inferred).

**Retained architecture, unchanged by hardware confirmation — no new service introduced:**

| Component | Recommended local-hosting arrangement | Status |
|---|---|---|
| Backend/API | Same as today — a long-running local process (or a local container), fronted by Caddy | Proposed |
| Frontend | Next.js, either the existing local dev-server pattern or a local production build (`next build && next start`) — recommend the production build for a pilot, not the dev server, for stability | Proposed |
| MongoDB | **Keep using Atlas** (Mumbai, unchanged, VERIFIED, D-08's data-region half not reopened) — local hosting is about *compute*, not the database; Atlas is already a managed, internet-reachable service, no local MongoDB instance needed | Proposed |
| Speech-to-text inference | Local, self-hosted, unchanged — this is already how it runs today (VERIFIED) | Unaffected |
| AI/LLM provider connectivity | Outbound-only (Gemini API calls from the local machine) — no inbound requirement, no change needed from today's pattern | Unaffected |
| Background workers | The Canary accuracy worker already runs this way (VERIFIED) — new Phase 3 workers (if any async processing is ever needed) would follow the same local-process pattern, not a new orchestrator | Proposed |
| WebSocket connectivity | Unaffected by Phase 3 — the relay's existing WebSocket path is a separate concern from the new HTTP-based connector/OAuth work | Unaffected |
| File/temp-data storage | Local disk, same as today for the Parakeet model file and any benchmark artifacts — no new requirement from Phase 3 itself, since no connector stores large files | Proposed |
| Network exposure | **This is where local hosting has a real, structural cost** — see §4 for the OAuth-specific consequence | Flagged |
| Reverse proxy/HTTPS | Caddy already fills this role (VERIFIED); OAuth providers generally require HTTPS redirect URIs (GENERAL KNOWLEDGE) — Caddy + a real domain, or a tunnel's own HTTPS termination, both satisfy this; a bare `http://localhost` callback is only acceptable for providers that explicitly permit it for local development (GENERAL KNOWLEDGE: several do, for a *development* OAuth client specifically, not a production one) | Proposed, pending §4 |
| Backup/recovery | Atlas's own backup status is a separate, already-open Phase 0 item (D-16, unchanged, not touched here) — nothing new for Phase 3's own data unless/until `ActionProposal`/audit records need their own backup policy, an open question (§16) | Flagged, open |
| Monitoring/logs | Extend the already-flagged `/healthz` gap (P3.0) to also cover connector health (P3.1 §12) — still proposed, not built | Proposed |

**Explicitly not introduced by this plan:** a local MongoDB instance (Atlas stays, per the table above),
Kubernetes, any new cloud service, or any new orchestration system. Confirming real hardware changes nothing
about this — the architecture was already the simplest sufficient shape for a single-machine pilot before
the hardware was known, and stays that way now that it is.

### Pilot resource-validation checklist (to run once P3.2 code exists — not run now, no measurements invented)

This checklist exists so a future capacity claim is backed by a real number on the confirmed machine, not a
guess extrapolated from its spec sheet:

1. Measure actual CPU and memory usage with the complete stack running (API + relay + Canary worker +
   Next.js + Caddy) under no load, then under one live transcription session.
2. Measure memory specifically during simultaneous local ASR (Parakeet) and Canary inference — the two
   together, not each measured in isolation, since that's the real contention case.
3. Measure model loading time and steady-state inference latency on this specific M4/16GB machine — prior
   measurements in this project's history were taken on different hardware and must not be assumed to carry
   over.
4. Measure actual disk consumption of the full stack (model files, logs, any Phase 3 data) and the real
   APFS-container-level free space (`diskutil apfs list`, not just `df -h /`) — resolving the §3 table's own
   "not yet measured" note above.
5. Verify process restart and crash recovery for each of the five local processes individually.
6. Verify every process starts cleanly after a full macOS reboot, unattended (no one logged in to run
   `start_all.sh` by hand) — directly relevant to §5's Keychain-availability concern below.
7. **Only after 1-6 produce real numbers**, establish a measured concurrency baseline (how many simultaneous
   sessions this specific machine actually sustains) — no specific concurrent-session capacity is claimed
   anywhere in this document in advance of that measurement.

## 4. OAuth redirect and callback strategy

**The core problem, stated plainly: a local machine behind no public DNS and no stable public IP cannot
receive an inbound OAuth callback or a provider webhook directly, by default.** Local hosting does not
remove the OAuth requirement (per instruction) — it changes how the callback actually reaches the app.

**Options, compared, not all recommended equally:**

| Mechanism | How it works | Fit for local-hosting pilot |
|---|---|---|
| **Secure tunnel (e.g. ngrok-class)** | A tunnel service exposes a public HTTPS URL that forwards to the local machine — **already the exact pattern this project uses today** (VERIFIED, `start_all.sh`'s ngrok line) | **Recommended for the pilot.** Reuses existing, working infrastructure; the OAuth redirect URI is just the tunnel's own HTTPS URL + callback path |
| Public HTTPS via a real domain pointed at the local machine (port forwarding) | Requires router/firewall configuration most home/office networks don't expose by default, and a stable public IP or dynamic-DNS setup | Not recommended for a pilot — this is exactly the kind of network configuration `reliability-refactor`'s own history shows caused a real, documented failure (a port-80-forward/firewall-admin-access blocker that caused a same-day revert back to a tunnel) — cross-branch precedent, not this branch's own code, cited because it's directly relevant prior experience with this exact problem |
| Polling instead of a webhook | ScriptLiv's own backend periodically asks the provider "anything new?" instead of waiting for a push | Works for *some* OAuth flows (the authorization-code callback itself still needs a reachable redirect URI even if ongoing webhooks are polled instead) — recommend polling for ongoing provider events (e.g. calendar sync) where the provider supports it, but **the OAuth callback itself still needs the tunnel**, polling doesn't remove that one requirement |
| A fixed, non-tunneled public endpoint (e.g. a small cloud-hosted relay just for OAuth callbacks, forwarding to the local machine) | A hybrid — technically cloud infrastructure for one narrow purpose | **Explicitly not recommended now** — this is exactly the kind of "cloud infrastructure" the owner's own decision just deferred; revisit only if the tunnel approach proves unreliable in practice |

**Per-integration reachability requirement:**
- **Google Calendar / Google Meet OAuth:** needs a reachable HTTPS redirect URI at authorization time —
  tunnel-based, per above. Google's own OAuth console supports registering a tunnel-provided HTTPS URL as a
  redirect URI for a development-mode OAuth client (GENERAL KNOWLEDGE); a verified *production* client
  typically has stricter domain-ownership requirements, relevant only once this moves to the architecture
  document's §20 future cloud decision, not now.
- **Jira OAuth (3LO):** same shape — needs a reachable HTTPS callback at connect-time, same tunnel approach.
- **Ongoing provider events** (if Google Calendar push notifications or Jira webhooks are ever added beyond
  the initial draft-only scope): **do not assume the local machine can receive these directly** — either
  keep the tunnel running continuously (operationally fragile for a long-lived webhook receiver, since a
  free-tier tunnel's URL is not guaranteed stable across restarts, per this project's own prior experience)
  or prefer polling for the pilot stage specifically, revisiting a persistent-webhook design only once a
  more stable, non-local reachability story exists.

**Other OAuth requirements, confirmed still fully applicable to local hosting (per instruction):**
- **State/CSRF protection:** a server-generated, single-use, short-TTL `state` value, same discipline as the
  existing email-verification token design (VERIFIED precedent) — local hosting changes nothing here.
- **PKCE:** use wherever the provider supports it (Google, Jira — GENERAL KNOWLEDGE, re-verify per provider
  at build time) — again unaffected by local vs. cloud hosting.
- **Provider application registration:** Google/Jira apps must be registered regardless of where the backend
  runs; a *development*-mode app is appropriate for the pilot (fewer users, relaxed verification), with a
  move to a verified/production app tracked as part of the eventual cloud-deployment decision (architecture
  document §20), not now.
- **Secure callback handling:** validate `state`, exchange the code over a server-to-server HTTPS call (never
  trust anything from the client beyond the authorization code itself), same regardless of hosting location.

**Status: Requires owner approval** (on the tunnel-based approach specifically, since it's the one piece of
infrastructure this plan asks to keep relying on rather than replace). **Confirming the pilot host's hardware
and OS (§3) does not itself approve this approach** — hardware confirmation and the OAuth-callback-mechanism
decision are two separate questions; this one remains open on its own terms, carried forward unchanged, not
resolved as a side effect of §3's update.

## 5. Credential encryption and key management

**Do not use a local `.env` file alone as "encryption"** (explicit instruction, and correct — a `.env` file
is plaintext configuration, not an encryption mechanism, regardless of file permissions).

**Resolved pilot decision (2026-12-11) — replaces the prior OS-alternatives table:**

**macOS Keychain Services is the authoritative local KEK store for the pilot**, now that the pilot host is
confirmed macOS (§3). Architecture, unchanged in shape from P3.1 §11's envelope-encryption design, now
concrete rather than conditional:

- **One DEK per `ConnectorCredential`**, generated at connect-time, encrypting that credential's token
  material with **AES-256-GCM** (authenticated encryption — tampering is detected, not just confidentiality
  protected, satisfying the "authenticated encryption" requirement directly).
- **The KEK lives in macOS Keychain Services, not anywhere in application data, source, `.env`, MongoDB, or
  git** — encrypted DEKs and token ciphertext are stored in MongoDB (alongside the rest of
  `ConnectorCredential`); the KEK itself never leaves the Keychain.
- **Application-specific Keychain identifier:** the Keychain item uses a dedicated service name
  (e.g. `com.snypar.scriptliv.connector-kek`, exact string TBD at build time) and account identifier scoped
  to this application only — never a shared or generic Keychain entry another app could collide with or
  read.
- **No hardware-backed-protection claim is made here.** macOS Keychain Services provides OS-level access
  control (gated by the user's own login/Keychain unlock), but **whether the specific API path used actually
  invokes Secure Enclave-backed storage depends on which Keychain API and key type are chosen at
  implementation time** — this document does not claim hardware-backed protection until that specific
  mechanism is verified at build time, per instruction. Treat "hardware-backed" as a possible outcome to
  confirm, not an assumed property of "using the Keychain" in general.
- **Access permissions and startup retrieval, explicitly distinguishing two different runtime contexts (per
  instruction — do not assume they behave identically):**
  - **Interactive terminal/session context** (e.g. running `start_all.sh` manually, logged in): Keychain
    access typically prompts for unlock if the login keychain is locked, or succeeds silently if already
    unlocked for the session — GENERAL KNOWLEDGE, standard macOS behavior, not yet verified against this
    specific application's actual Keychain access pattern.
  - **Background/unattended service context** (e.g. a LaunchAgent/LaunchDaemon starting at boot with no one
    logged in, directly relevant to §3's checklist item 6, "starts cleanly after a full macOS reboot,
    unattended"): Keychain access for a background process **cannot be assumed to behave the same as an
    interactive session** — a locked login keychain with no one present to unlock it is a real failure mode
    that must be designed for explicitly (e.g. via an access-control-list entry granted to the specific
    service/binary at setup time, GENERAL KNOWLEDGE, exact mechanism to confirm at build time), not assumed
    away.

**Required tests (explicit, per instruction — these are the actual acceptance bar for P3.2.4, not a
suggestion):**
1. Initial KEK creation — a fresh install creates exactly one KEK in Keychain, never silently creates a
   duplicate on a second run.
2. KEK retrieval — a running process can fetch the existing KEK without recreating it.
3. Credential encryption/decryption round trip — a token encrypted with a DEK, DEK wrapped by the KEK,
   survives a full encrypt→store→retrieve→unwrap→decrypt cycle byte-for-byte.
4. Authentication-tag/tampering failure — a deliberately corrupted ciphertext or tag fails decryption
   loudly (an exception/error), never silently returns wrong or partial plaintext.
5. Application restart — the same KEK is retrieved after the process restarts, not regenerated.
6. **macOS reboot and subsequent service startup** — specifically the unattended/background case flagged
   above; this is the test most likely to surface a real gap between "works when I'm logged in testing it"
   and "works for a real pilot running unattended."
7. Keychain unavailable or locked — the application fails safely (connector marked needing reauthorization,
   per the "lost KEK" behavior below) rather than crashing or falling back to an insecure alternative.
8. Missing KEK and safe connector reauthorization behavior — same outcome as test 7, confirming the
   documented recovery path actually fires in code, not just in this document's prose.
9. KEK rotation and DEK re-wrapping — rotating the KEK re-wraps every existing DEK without needing to
   decrypt/re-encrypt the token ciphertext bodies themselves (the standard envelope-encryption benefit,
   confirmed by test, not just asserted).

**Future portability (explicitly not a pilot decision, retained only as a forward-looking note):** if
cross-platform (Linux/Windows) support is ever needed later, the same DEK/KEK envelope shape carries over —
only the KEK-storage backend changes (a secret-service/libsecret store or a file-based fallback on Linux,
DPAPI on Windows). This is deferred to whenever that need actually arises, not designed in detail now, and
is not an open pilot decision — the pilot decision (Keychain, on this confirmed macOS host) is resolved.

**Non-negotiable requirements, restated as design constraints:**
- Access and refresh tokens are **never** stored in plaintext — only as DEK-encrypted ciphertext.
- The KEK is **never** hardcoded in source, **never** committed to git, **never** stored in the same
  location as the encrypted data it protects (defeats the purpose of separating them).
- Logging/error paths redact token material and the KEK itself unconditionally — extend the same discipline
  P3.1 §11 already specified, now naming the local-file KEK path specifically as something that must never
  appear in a log line either.

**Backup and recovery implications:** if the KEK is backed up, it must be backed up **separately** from the
encrypted credential data (same separation principle, applied to backups) — backing both up together in the
same archive defeats the design. **If the local encryption key is lost:** every encrypted credential becomes
permanently unrecoverable — the correct, safe response is **not** to attempt any recovery of the ciphertext,
but to mark every affected `Connector` as revoked/needs-reauthorization and have the user reconnect each one
— data loss of the credential itself is acceptable and expected in this scenario; data loss of the
*transcripts/artifacts* those credentials point to is not, and is unaffected (Phase 2 data is never encrypted
by this mechanism, only OAuth tokens are).

**Credential revocation and rotation:** revocation (per P3.1 §11) deletes the DEK-encrypted token material
immediately; KEK rotation re-wraps every existing DEK without needing to decrypt/re-encrypt every token body
(standard envelope-encryption benefit, unaffected by local vs. cloud hosting) — a rotation procedure/schedule
is still an open policy question (P3.1 §17 item 9, unchanged, not resolved here).

**Status: KEK mechanism resolved (macOS Keychain Services) — Requires owner approval on the implementation
itself** (the real encryption module and the 9 tests above), per P3.2.4's own approval gate in §13. Resolving
*which* mechanism to use does not pre-approve the code that implements it.

## 6. Workspace data model

(Elaborating P3.1 §10's `Workspace`/`WorkspaceMembership`/`WorkspaceRole` for P3.2's actual build scope —
no new entities introduced beyond what P3.1 already proposed.)

- **Workspace**: `_id`, `name`, `owner_user_id`, `created_at`. No `workspace_id` field needed on any
  *existing* collection (sessions/artifacts/etc.) — those stay exactly as they are (§9).
- **WorkspaceMembership**: `_id`, `workspace_id`, `user_id`, `role`, `joined_at`. One document per
  user-per-workspace. A unique index on `(workspace_id, user_id)` prevents duplicate memberships — same
  indexing discipline every existing collection already follows (VERIFIED pattern, `db.py::ensure_indexes`).
- **WorkspaceRole**: an enum (`owner`/`admin`/`member`/`viewer`) stored as a plain string field on
  `WorkspaceMembership`, not its own collection — simplest sufficient choice, per YAGNI, revisit only if a
  real need for role-level metadata (beyond a name) ever appears.
- **Implicit personal workspace**: **not a stored document at all for most users.** When a request carries
  no explicit `workspace_id`, the backend treats the calling `user_id` as its own personal workspace, with
  that user as sole Owner, resolved in code, not read from a database row. A real `Workspace` document is
  only created the moment a user actually creates a *shared* (multi-member) workspace. This is the
  zero-migration mechanism promised in P3.1 §4 and your own instruction — existing users need nothing
  written to the database on their behalf for this to work.

## 7. Membership and role model

Four roles, matching P3.1 §5 exactly, not re-litigated here. P3.2's own scope is enforcing them correctly at
the API layer (§8), not redesigning them.

## 8. Authorization matrix

| Operation | User (own personal workspace) | Shared Workspace Owner | Shared Workspace Admin | Shared Workspace Member | Shared Workspace Viewer |
|---|---|---|---|---|---|
| Create/delete the workspace | N/A (no explicit workspace exists) | Create: yes. Delete: yes | No | No | No |
| Invite/remove members | N/A | Yes | Yes | No | No |
| Configure a new connector | Yes (personal connector) | Yes | Yes | No | No |
| Use a configured connector / request an action | Yes | Yes | Yes | Yes | No |
| Approve a proposed action | Yes (for their own personal-workspace proposals) | Yes | Yes | OPEN QUESTION (P3.1 §17 item 6) | No |
| Read transcripts/artifacts | Yes (own data) | Yes | Yes | Yes | Yes |

**Every row above must be enforced server-side, on every request, re-checked at call time — never inferred
from a frontend state or cached from a prior check** (explicit instruction, and the same discipline every
existing M1-M9 router already follows for `owner_id` checks, VERIFIED precedent to extend, not a new pattern
to invent).

## 9. Existing-user compatibility plan

**No database migration runs.** The mechanism is entirely the implicit-personal-workspace resolution in §6:
an existing user's `sessions`/`artifacts`/`qa_turns`/`feedback`/`subscriptions`/`usage_*` documents are never
touched, never gain a new field, never get copied anywhere. The moment Phase 3 code ships, every existing
user already "has" a personal workspace, resolved in code from their existing `user_id` — **this is safe and
reversible precisely because it writes nothing**: if P3.2 needed to be rolled back entirely, there is no
migration to undo, because none ran.

**The only place this requires new code to check correctly:** any new P3.2 endpoint that accepts an optional
`workspace_id` must correctly default to "treat the caller's own `user_id` as the workspace" when that
parameter is absent — a single, testable piece of logic, not a migration.

## 10. Connector data model

As proposed in P3.1 §10 (`Connector`, `ConnectorCredential`, `ConnectorPermission`), unchanged by this
document — P3.2 is where these actually get built. Key addition for local-hosting context specifically:
`ConnectorCredential`'s encryption fields now explicitly include a `kek_reference` (which KEK/key-storage
mechanism, per §5's table, encrypted this particular DEK) — needed so a future migration from a local KEK to
a cloud-managed one (§20) can re-wrap credentials without ambiguity about which old mechanism protected which
row.

**Connection health / token expiry / revocation:** as specified in P3.1 §11 — the Credential Manager checks
and refreshes proactively, marks a `Connector` as needing reauthorization on refresh failure, never silently
retries forever.

## 11. API and event proposals

Same route shapes proposed in P3.1 §13, with the workspace layer now explicit:
- `POST /v1/workspaces`, `GET /v1/workspaces`, `POST /v1/workspaces/{id}/members`, `DELETE
  /v1/workspaces/{id}/members/{user_id}` — all requiring the caller to be resolved into a role (§8) before
  any write proceeds.
- `POST /v1/workspaces/{id}/connectors/{provider}/connect` → redirects to the provider via the tunnel-based
  callback (§4); `GET /v1/connectors/{provider}/callback` → validates `state`, exchanges the code, encrypts
  and stores the resulting tokens (§5); `DELETE /v1/connectors/{id}` → revokes.
- No `ActionProposal`/approval routes in P3.2's own scope — those are P3.3/P3.4 (§13).
- **Recommend direct function calls between the new Workspace/Connector modules, not an event bus** — same
  "prefer current architecture over premature infrastructure" reasoning as P3.1 §13.

## 12. Security requirements

- **Cross-workspace isolation:** a request authenticated as a member of Workspace A must never be able to
  read or act on Workspace B's connectors, memberships, or (once they exist) action proposals — test this
  explicitly, mirroring the cross-user isolation tests every M1-M9 router already has (VERIFIED pattern).
- **IDOR prevention:** every lookup by id (`connector_id`, `membership_id`, etc.) must also check that the
  resolved object actually belongs to a workspace the caller is a member of — never trust an id alone.
- **Role enforcement:** per §8's matrix, server-side, every time.
- **Credential encryption:** per §5.
- **Secret redaction:** per §5's logging requirement.
- **OAuth CSRF protection:** per §4's `state` handling.
- **Membership revocation:** removing a member immediately revokes their ability to use workspace connectors
  — their own *personal* connectors are unaffected (§6).
- **Connection revocation:** per P3.1 §11 — immediate, irreversible deletion of the encrypted credential.
- **Deletion propagation:** removing a member must **not** cascade-delete workspace-owned connectors or
  artifacts (P3.1 §4's explicit rule) — the M9 deletion-cascade fix from this session is the right *pattern*
  to study for how to scope a delete narrowly, not a precedent to copy literally (that fix was about a
  different relationship — account/session deletion, not membership removal).
- **Security tests required before P3.2 is considered complete:** cross-workspace isolation, IDOR attempts on
  every new id-based lookup, role-escalation attempts (a Member trying to call an Admin-only endpoint),
  credential-encryption round-trip (encrypt → store → retrieve → decrypt → matches original, never exposed
  as plaintext in between), revocation-blocks-future-use.

## 13. Implementation milestones (P3.2.1–P3.2.6)

**P3.2.1 — Workspace data model and personal-workspace compatibility.**
*Scope:* `Workspace`/`WorkspaceMembership` collections and indexes; the implicit-personal-workspace
resolution logic (§6/§9). *Dependencies:* none beyond P3.1's approval. *Deliverables:* the two new
collections (created only when this milestone is actually built, not now); the resolution function; its
tests. *Security requirements:* none new yet — no connector/credential exists at this stage. *Tests:* a
workspace can be created with a sole Owner; an existing user with no explicit workspace resolves correctly
to their own personal one; no existing M1-M9 test regresses. *Acceptance criteria:* criteria 1-3 from §14.
*Rollback:* trivial — delete the two new, empty collections; nothing else was touched. **Owner approval
gate:** review of the actual resolution logic before §8's authorization checks are built on top of it.

**P3.2.1 Owner Decision (SIGNED 2026-12-11): Accepted.**

The owner reviewed the P3.2.1 implementation (`app/workspaces.py`, `app/db.py`'s one additive index,
`tests/test_workspaces.py`), its focused review findings, and their remediation, and accepts it as built.

- **Implementation:** `Workspace`/`WorkspaceMembership` data model, the one required unique compound index,
  the canonical-prefix identity-resolution function (`resolve_workspace_identity`), and shared-workspace
  creation with partial-failure compensation (`create_shared_workspace`) — all as scoped in this section.
- **Review and remediation, folded into the accepted implementation, not carried forward as exceptions:**
  the initial implementation's ambiguous-write-outcome handling and the owner-role-invariant gap in
  `_ensure_owner_membership` were found by a targeted review and fixed in the same milestone, before this
  acceptance — both are now resolved, verified by dedicated tests proving persisted state, not just
  asserted. A minor test-coverage gap on whitespace-only identifiers was found and closed the same way.
- **Tests:** 25/25 passed (`tests/test_workspaces.py`). Full backend regression: 818 passed, 4 skipped (was
  793 before this milestone began — +25 net, zero regressions at any point).
- **Scope of what this acceptance covers:** the data/service layer only — no HTTP router, no membership
  authorization, no connector model exists yet, consistent with P3.2.1's own deliberately narrow scope.
  Nothing here constitutes acceptance of any later P3.2.x milestone.
- **Known, accepted scope boundary, not a defect:** `create_shared_workspace` does not protect against a
  blind, full end-to-end retry minting a second, different workspace (no request-level idempotency key
  exists in this milestone's data model) — disclosed, not hidden, carried forward as a note for whoever
  next touches workspace creation, not as an open exception requiring further action now.

**Milestone 3.2.1 (Workspace Identity & Personal-Workspace Compatibility) is formally closed as ACCEPTED.**

**P3.2.2 — Membership, roles, and backend authorization.**
*Scope:* invite/remove-member endpoints; the §8 authorization matrix enforced as real middleware/dependency
checks on every new and existing-but-now-workspace-aware route. *Dependencies:* P3.2.1. *Deliverables:* the
role-check dependency function (reusable across every future connector route); invite/remove endpoints; their
tests. *Security requirements:* §12's cross-workspace-isolation and IDOR tests, written now, before any
connector exists to make them more complex later. *Tests:* every role in §8's matrix, positive and negative
cases. *Acceptance criteria:* criteria 4-5. *Rollback:* remove the new endpoints and the role-check
dependency; P3.2.1's data model is unaffected. **Owner approval gate:** review of the authorization matrix as
actually implemented, before any connector can rely on it.

**P3.2.3 — Connector ownership and permission model.**
*Scope:* `Connector`/`ConnectorPermission` collections (not `ConnectorCredential` yet — that's P3.2.4);
ownership resolution (workspace vs. personal, §10); permission grants. *Dependencies:* P3.2.2 (needs real
roles to grant permissions against). *Deliverables:* the two collections; ownership/permission-check logic;
tests. *Security requirements:* a connector's ownership must be immutable after creation (reassigning
ownership is out of scope, an explicit non-goal, simplest safe choice). *Tests:* a personal connector is
never usable by anyone but its owner; a workspace connector respects `ConnectorPermission` grants exactly.
*Acceptance criteria:* criterion 6-7. *Rollback:* remove the two collections; no credential material exists
yet to worry about losing. **Owner approval gate:** review of the ownership-immutability decision
specifically, since changing it later is harder than deciding it correctly now.

**P3.2.3 Owner Decision (SIGNED 2026-12-12): Accepted.**

The owner reviewed the P3.2.3 implementation (`app/connectors.py`, `app/routers/connectors.py`, the D2
touch-point in `app/routers/workspaces.py`, `app/db.py`'s new indexes, `tests/test_connectors.py`,
`tests/test_connectors_api.py`), the decision-finalization record (§20.13, D1/D2/D4/D5 all OWNER APPROVED
2026-12-12), and a focused read-only security review covering provider-identifier safety and connector
ownership consistency, and accepts it as built.

- **Implementation:** the `connectors`/`connector_permissions` data model and indexes; ownership resolution
  reusing `WorkspaceIdentity`/`require_role` unmodified; the full permission matrix (role-governed
  create/configure/grant/revoke; grant-governed "use" via `can_use_connector`); the D5 action taxonomy with
  `"privileged"` structurally excluded from every grant; D2's member-removal grant cleanup, composed around
  the unmodified `app/workspaces.py::remove_member`; the seven-route HTTP API — all as scoped in this
  section and detailed in §20.15.
- **Security review, folded into the accepted implementation as disclosed, non-blocking notes, not
  exceptions requiring further action now:** the review (this same exchange) found no real vulnerability.
  Two theoretical, database-corruption-only gaps were identified and are carried forward as hardening notes
  for whoever next touches this module, not as defects in what was built: (1) a directly-tampered or
  malformed ownership field (reachable only by bypassing the API entirely, e.g. a manual database edit)
  degrades to an unhandled `KeyError` → generic `500`, rather than a deliberately-raised
  `ConnectorNotFound` → `404`; both fail closed (no unauthorized access is ever granted either way), but the
  former is accidental, not engineered. (2) No test directly simulates a tampered ownership field via
  `db.connectors.update_one`, nor an adversarial `provider` string — the safety of both was confirmed by
  code tracing (no code path reads `provider` for dispatch; `owner_canonical` is never consulted by any
  authorization check), not by a dedicated test. Provider-identifier safety itself: confirmed adequate for
  this metadata-only milestone — no allowlist exists, and none is needed yet, since nothing in this
  codebase branches on `provider`'s value; this must be revisited once P3.2.5+ adds a real provider
  integration that does.
- **Tests:** 55/55 passed (`tests/test_connectors.py` 34, `tests/test_connectors_api.py` 21). Full backend
  regression: 911 passed, 4 skipped (was 856/4 before this milestone began — +55 net, zero regressions at
  any point). `tests/test_workspaces.py`/`test_workspaces_api.py` unchanged at 63/63, confirming the single
  authorized D2 touch-point broke nothing in the already-accepted P3.2.2 surface.
- **Scope of what this acceptance covers:** connector ownership, the permission matrix, the action
  taxonomy, and D2's grant-cleanup integration — exactly P3.2.3 as authorized, nothing beyond it. **Does
  NOT cover:** any OAuth flow, token exchange/refresh, or encrypted credential storage (P3.2.4/P3.2.5,
  untouched); workspace-deletion's effect on connectors (D3, still `BLOCKED` on P3.1 §17 item 7, unchanged
  and unresolved by this acceptance); Google Meet/Calendar/Jira integration specifics; any later P3.2.x
  milestone. Nothing here constitutes acceptance of any of those.
- **Known, accepted scope boundaries, not defects:** `provider` has no fixed allowlist (disclosed judgment
  call, §20.15, re-confirmed safe by this review); no HTTP route lists a connector's own permission grants
  (not in the approved contract); the two theoretical gaps from the security review above.

**Milestone 3.2.3 (Connector Ownership and Permission Model) is formally closed as ACCEPTED.**

**P3.2.4 — Local-first encrypted credential storage.**
*Scope:* `ConnectorCredential`; the DEK/KEK envelope-encryption implementation; macOS Keychain Services as
the resolved local KEK-storage mechanism (§5), including the 9 required tests specified there.
*Dependencies:* P3.2.3 (a credential belongs to a `Connector`).
*Deliverables:* the encryption/decryption module; the KEK-storage integration; tests proving no plaintext
token ever persists or logs. *Security requirements:* §12's credential-encryption round-trip test is the
core deliverable's own acceptance test — this milestone is not done until that test exists and passes.
*Tests:* round-trip encryption; redaction in logs (a deliberately-triggered error path must not leak a
token); lost-KEK behavior (§5) produces the documented "mark connector revoked" outcome, not a crash or a
silent plaintext fallback. *Acceptance criteria:* criterion 8. *Rollback:* this is the milestone most worth
getting right before building further — if Keychain-based storage proves unworkable in practice (e.g. the
background/unattended-service access gap §5 flags turns out to be a real blocker), rolling back means
re-doing this milestone with the file-based fallback noted in §5's future-portability note, not touching
P3.2.1-3.
**Owner approval gate:** explicit review of the real encryption implementation (not just the design) before
any real OAuth token is ever stored through it — matching P3.1 §16's own P3.2 approval gate.

**P3.2.5 — OAuth foundation and lifecycle.**
*Scope:* authorization-code-flow initiation, `state` generation/validation, PKCE, the tunnel-based callback
handling (§4), token exchange, calling into P3.2.4's encryption to persist the result, refresh, revocation,
error handling, audit events for each lifecycle transition. *Dependencies:* P3.2.4. *Deliverables:* the
connect/callback/revoke endpoints (§11); the refresh scheduler/trigger; tests, run against each target
provider's own sandbox/test-app mode, never a real customer account (explicit constraint, unchanged from
every prior Phase 3 document). *Security requirements:* §12's OAuth-CSRF and revocation-blocks-future-use
tests. *Tests:* a forged/replayed `state` is rejected; a revoked connector's token is provably unusable
afterward; a refresh failure correctly marks the connector needing reauthorization rather than silently
failing open. *Acceptance criteria:* criteria 9-10. *Rollback:* remove the OAuth endpoints; P3.2.1-4's
foundation is unaffected, since no real credential needs to exist for those to have been tested. **Owner
approval gate:** review of a real (sandbox) end-to-end connect→use→revoke cycle before this is considered
done.

**P3.2.6 — Security hardening and regression testing.**
*Scope:* the full §12 security-test suite, run together; a full regression pass confirming M1-M9 and every
pre-existing test still passes unchanged; documentation of what's genuinely ready vs. still open heading into
P3.3. *Dependencies:* P3.2.1-5 all complete. *Deliverables:* the test suite itself; a short closing report,
same discipline as M1-M9's own acceptance records. *Security requirements:* this milestone's entire point.
*Tests:* everything in §12, run as one suite, plus the full existing backend/frontend suites for regression.
*Acceptance criteria:* criteria 11-13. *Rollback:* N/A — this milestone doesn't add new functionality, only
verifies 3.2.1-5's. **Owner approval gate:** the formal P3.2 acceptance decision, mirroring M1-M9's own
signed-record convention — this is the gate that actually closes P3.2 and authorizes starting P3.3.

## 14. Test strategy

Every milestone above gets its own focused tests, run alongside (never replacing) the existing M1-M9 and
pre-Phase-2 test suites. **No existing test file is modified by this plan** — new test files only, same
convention every Phase 2 milestone already followed (`test_decisions.py`, `test_action_items.py`, etc., each
its own file, never sharing helpers across types by that codebase's own stated design choice). Sandbox/
test-mode only for any real OAuth provider interaction (P3.2.5) — never a real customer account, never
production credentials, matching every constraint already given across every Phase 3 document so far.

## 15. Acceptance criteria

The 13 criteria you specified, unchanged, plus 3 added based on this plan's own findings:

1. Existing users continue to access their accounts. *(§9)*
2. Existing data remains accessible without a destructive migration. *(§9 — no migration runs at all)*
3. Each user receives an implicit personal workspace. *(§6)*
4. Workspace membership is enforced on the backend. *(§8, §12)*
5. A user cannot access another workspace's records without authorization. *(§12, cross-workspace isolation)*
6. Personal connections cannot automatically become workspace connections. *(§10 — ownership is immutable
   after creation, P3.2.3)*
7. Workspace connections have explicit access permissions. *(§10, `ConnectorPermission`)*
8. Credential records never expose plaintext tokens. *(§5, §12 — the round-trip test is the proof)*
9. Token revocation prevents future use. *(§5, §12)*
10. OAuth state validation rejects invalid callbacks. *(§4, §12)*
11. Existing Phase 1 and Phase 2 functionality remains unaffected. *(verified by the full regression run in
    P3.2.6 — exact pass counts recorded at that time, not invented now)*
12. All new functionality has automated tests. *(§14)*
13. Rollback and migration compatibility are documented. *(§13, each milestone's own rollback note; overall:
    trivial, since nothing is migrated)*
14. **(Added)** The chosen local KEK-storage mechanism is confirmed appropriate for the actual pilot
    machine's OS before P3.2.4 is considered complete — not assumed from this dev environment's own OS.
15. **(Added)** The OAuth tunnel-based callback approach is demonstrated working end-to-end against at least
    one real provider's sandbox before P3.2.5 is considered complete.
16. **(Added)** No new endpoint introduced by P3.2 is reachable without passing through the §8 authorization
    check — confirmed by a deliberate "forgot to add the check" style negative test on each new route, not
    just positive-path testing.

## 16. Risks and unresolved questions

- **Resolved, no longer a risk:** the pilot machine's OS/hardware (§3) — confirmed Mac mini, M4, 16GB,
  macOS 26.7.1. The KEK mechanism (§5) is correspondingly resolved to macOS Keychain Services.
- **Still open:** whether the existing ngrok-class tunnel is stable enough for a real (even small) pilot's
  OAuth/webhook needs over time, versus just short dev sessions, is unverified — this project's own history
  already shows one tunnel-related production attempt reverted due to a network-configuration blocker; worth
  planning for the tunnel itself needing attention, not assuming it "just works" indefinitely. Confirming the
  pilot host's hardware does not resolve this — it is a separate, still-open approval (§18 item 2).
- **Still open:** whether Members can self-approve actions (P3.1 §17 item 6) — affects §8's table's one
  "OPEN QUESTION" cell — resolve before P3.4, not blocking for P3.2 itself since no approval flow exists yet.
- **Still open:** `ExternalActionAudit`/credential-backup retention policy (P3.1 §17 item 9) — doesn't block
  P3.2 (no audit records exist yet) but should be settled before P3.3/P3.4.
- **New, from §5's access-permission analysis:** whether Keychain access actually succeeds for an unattended
  background/service process after a macOS reboot with no one logged in (§3 checklist item 6, §5 test 6) is
  genuinely unverified until that specific test is run — flagged here as a real risk, not assumed to work
  just because Keychain is the chosen mechanism.

## 17. Rollback strategy

Summarized from each milestone's own note in §13: **every P3.2 sub-milestone is rollback-safe because none of
them migrate existing data.** The worst case at any point is deleting newly-created, empty-or-near-empty
collections and removing new endpoints/modules — Phase 1/2 data and functionality are never in the blast
radius of a P3.2 rollback, by construction (§9).

## 18. P3.2.2 preparation — Membership, roles, and backend authorization (design only, not implemented)

**Status: PREPARATION AUTHORIZED (2026-12-11). Implementation is NOT authorized by this preparation** —
same two-step discipline P3.2.1 itself went through (a plan existed in §13 well before implementation was
separately authorized). This section elaborates that plan into something implementation-ready, grounded in
the now-real `app/workspaces.py` module, not the hypothetical one §7/§8 originally described.

**What P3.2.1 already gives this milestone to build on (VERIFIED, re-read directly, not assumed):**
`resolve_workspace_identity(db, user, requested_workspace_id) -> WorkspaceIdentity` (personal-vs-shared
resolution, already fails closed on unknown/malformed ids); `workspace_memberships` documents with a plain
string `role` field; `WorkspaceNotFound` as the existing fail-closed exception for an unresolvable shared
workspace. P3.2.2 does not re-implement any of this — it is the next layer on top.

### 18.1 The house convention this design follows, confirmed before designing anything

Re-read `app/routers/sessions.py::_owned` directly for this preparation, not recalled from memory: ownership
is checked by folding it straight into the query (`{"session_id": ..., "owner_id": uid}`) and a **missing OR
not-yours** result both produce an identical `404 not_found` — the caller can never distinguish "doesn't
exist" from "exists but isn't yours." **P3.2.2's membership check must follow this exact convention**, not
invent a different one: "workspace doesn't exist" (`WorkspaceNotFound`, from P3.2.1) and "workspace exists
but you're not a member of it" (new) should both be externally indistinguishable — the same status code,
the same generic message — even though they're two different exceptions internally.

### 18.2 New data-layer function: `require_role` (proposed, in `app/workspaces.py` — extends it, doesn't replace anything in it)

```
_ROLE_RANK = {"viewer": 0, "member": 1, "admin": 2, "owner": 3}   # ordinal, not just a set

class WorkspaceAccessDenied(Exception):
    """Raised when the caller is not a member of the resolved shared workspace, or is a member with a role
    below the minimum required. Deliberately the SAME externally-visible shape as WorkspaceNotFound at the
    router layer (SS19.1) -- internally distinct so each case can be logged/tested precisely, never
    distinguishable to the caller."""

def require_role(db, identity: WorkspaceIdentity, min_role: str) -> dict:
    """Returns the effective membership info for `identity` if it satisfies `min_role`, raises
    WorkspaceAccessDenied otherwise.

    For a PERSONAL identity: always satisfies any role check -- a personal workspace has exactly one person
    in it, by definition, with full control over it. No `workspace_memberships` document is read or needed
    (consistent with P3.2.1's own "no DB write/read for personal" design) -- returns a synthetic
    {"role": "owner", ...} shape so callers don't need an `if identity.is_personal` branch of their own.

    For a SHARED identity: reads the real membership document for (identity.workspace_doc_id,
    identity.user_id). Missing membership -> WorkspaceAccessDenied (not WorkspaceNotFound -- the workspace
    itself was already confirmed to exist by resolve_workspace_identity; this is specifically "exists, but
    not for you"). Membership exists but role rank < min_role's rank -> WorkspaceAccessDenied. Otherwise
    returns the real membership document.
    """
```

This keeps the actual role-comparison logic pure and directly unit-testable (no FastAPI, no HTTP, matching
`workspaces.py`'s own established testing style from P3.2.1) — the HTTP-shape decision (map both
`WorkspaceNotFound` and `WorkspaceAccessDenied` to the same 404) belongs one layer up, in the router.

### 18.3 New router: `app/routers/workspaces.py` (does not exist yet — proposed shape only)

A thin FastAPI layer, following this codebase's own per-domain-router convention
(`routers/billing.py`, `routers/intelligence.py`, etc. — one file per domain, not a generic catch-all):

| Route | Purpose | Minimum role |
|---|---|---|
| `POST /v1/workspaces` | Create a shared workspace (`create_shared_workspace`, already built) | N/A — any authenticated user |
| `GET /v1/workspaces` | List workspaces the caller belongs to | N/A — scoped to the caller by construction |
| `POST /v1/workspaces/{id}/members` | Invite a member | Admin |
| `DELETE /v1/workspaces/{id}/members/{user_id}` | Remove a member | Admin (a Member/Viewer removing themself is a defensible exception to design explicitly, not assumed) |

A shared FastAPI dependency, e.g. `workspace_access(min_role)`, composes `resolve_workspace_identity` +
`require_role` and translates both `WorkspaceNotFound` and `WorkspaceAccessDenied` to the same `404
not_found` response — never a `403`, to match §18.1's "cannot distinguish" requirement precisely (a 403
would itself leak "it exists, you're just not allowed," which is exactly the distinction `_owned()`'s own
404-for-both convention is designed to avoid).

### 18.4 Refined authorization matrix (supersedes P3.1 §5/§8's earlier version with the resolved mechanism)

| Operation | Personal | Owner | Admin | Member | Viewer |
|---|---|---|---|---|---|
| Create a shared workspace | Yes (becomes Owner of the new one) | — | — | — | — |
| Invite/remove a member | Yes (N/A, no other members exist) | Yes | Yes | No | No |
| Remove *themself* | N/A | No (would leave the workspace ownerless — needs its own transfer-ownership design, not built here) | Yes | Yes | Yes |
| Read transcripts/artifacts | Yes | Yes | Yes | Yes | Yes |

**Member self-removal and Owner removal-of-self are both real, not-yet-designed edge cases**, surfaced here
rather than silently assumed — carried to §18 as open items, not resolved by this preparation.

### 18.5 Test plan (not written yet — this is what P3.2.2's own test suite will need to cover)

Direct, data-layer tests on `require_role` (mirroring P3.2.1's own style exactly): personal identity always
satisfies every role; missing membership raises `WorkspaceAccessDenied`; a Viewer fails an Admin-level check;
an Admin passes a Member-level check; an Owner passes every check. Router-level tests (once the router
exists): a non-member gets 404, never 403, for a real, existing workspace (the §18.1 convention, proven, not
just designed); the existing M1-M9 cross-user-isolation test *pattern* extended to workspaces specifically.

### 18.6 Explicit non-goals, carried over from §13 unchanged

Invitations' delivery mechanism (email, in-app notification, or a bare "add by user id" for the pilot — not
decided here), role *transfer* (changing who the Owner is), and the self-removal edge cases in §18.4 are
each their own open design question, not resolved by this preparation.

## 19. Explicit decisions requiring further owner approval

1. ~~Which local KEK-storage mechanism~~ — **resolved: macOS Keychain Services (§5).** What remains open is
   the *implementation* of P3.2.4 itself (the real encryption module and its 9 required tests), not the
   mechanism choice.
2. Confirmation that the tunnel-based OAuth callback approach (§4) is acceptable for the pilot, given the
   known prior reliability concern noted in §16 — **still open; resolving the pilot's hardware/OS does not
   resolve this, they are separate decisions.**
3. Whether a Member can self-approve an action (carried from P3.1 §17, still open, relevant to §8's table).
4. ~~Each of the six P3.2.x milestones' own approval gate~~ — **P3.2.1 is now signed and accepted (§13's own
   acceptance record). P3.2.2's preparation (§19) is authorized; P3.2.2's own *implementation* is a separate,
   not-yet-given approval** — P3.2.3–P3.2.6 remain entirely unauthorized, planning-only, in sequence.
5. The P3.2.6 formal acceptance decision that actually closes P3.2 and authorizes starting P3.3.
6. **New, from §18.4:** how Owner-removal-of-self and ownership transfer work — not designed, not decided.
7. **New, from §18.6:** the invitation delivery mechanism for P3.2.2 — not decided.
8. ~~Whether a workspace may hold more than one connector for the same provider~~ — **OWNER APPROVED
   (2026-12-12, D1 §20.13.1): allow multiple.** No uniqueness constraint on `(owner_canonical, provider)`.
9. ~~Whether removing a member should auto-delete that member's own user-specific `ConnectorPermission`
   grants~~ — **OWNER APPROVED (2026-12-12, D2 §20.13.2): auto-delete.** Role-based grants are unaffected;
   rejoining never auto-restores a deleted grant. Implementing this touches `remove_member`'s call site
   (P3.2.2, accepted, not reopened) — see §20.13.2's own dependency note.
10. **New, from §20.3:** workspace-deletion's effect on its connectors — **BLOCKED (D3 §20.13.3)**, on P3.1
    §17 item 7 (workspace-deletion lifecycle itself, still undecided); not resolved by this preparation, and
    not something the 2026-12-12 approval below resolves either — explicitly excluded from it.
11. ~~Whether P3.2.3's router should be built now or deferred entirely to P3.2.5~~ — **OWNER APPROVED
   (2026-12-12, D4 §20.13.4): build now.** The connector ownership/permission API (§20.6) ships in P3.2.3;
   provider-specific OAuth flows, encrypted credential storage, and any real external call remain excluded
   (§20.12), unchanged.
12. ~~The exact `granted_action_types` taxonomy for `ConnectorPermission`~~ — **OWNER APPROVED (2026-12-12,
   D5 §20.13.5): the five generic categories (`read`/`create`/`update`/`delete`/`privileged`)**, allowlisted,
   `privileged` structurally excluded from any role/user grant. Provider-specific extensions remain additive,
   decided when P3.3/P3.4 build the real action mapping, not invented here.

---

## 20. P3.2.3 preparation — Connector ownership and permission model (design only, not implemented)

**Status: PREPARATION ONLY. Implementation is NOT authorized by this section** — same two-step discipline
P3.2.1 and P3.2.2 each went through (a plan existed before implementation was separately authorized). This
elaborates §13's existing one-paragraph P3.2.3 scope into something implementation-ready, grounded in the
now-real, now-accepted `app/workspaces.py` and `app/routers/workspaces.py` (P3.2.1+P3.2.2, both signed), not
a hypothetical version of either. **No material design conflict was found between this preparation and the
existing P3.1/§13 baseline** — every recommendation below sits inside already-approved boundaries, except
the explicitly new open items added to §19 above (items 8-12), which are flagged, not silently decided.

### 20.1 Current implementation inventory (re-read directly for this preparation, not assumed from the architecture document)

**Already implemented (VERIFIED, read directly):**
- `app/workspaces.py`: `WorkspaceIdentity` (typed personal/shared, canonical-prefixed string),
  `resolve_workspace_identity`, `require_role` (ordinal rank, personal always satisfies, shared checked
  against a real `workspace_memberships` document), `create_shared_workspace`, `add_member`/`remove_member`
  with the Owner-only Admin-grant/removal policy (P3.2.2 remediation), `WorkspaceOwnerRemovalRefused`
  (unconditional), `WorkspaceAccessDenied`/`WorkspaceNotFound` (both map to the same 404 at the router).
- `app/routers/workspaces.py`: `POST/GET /v1/workspaces`, `POST .../members`, `DELETE .../members/{user_id}`
  — all authenticated via `current_user`, all authorized via `_require` (resolve + `require_role`).
- `app/db.py`: `workspaces`, `workspace_memberships` collections and their one unique compound index. **No
  `connectors`, `connector_permissions`, or `connector_credentials` collection or index exists anywhere.**
- `app/main.py`: registers `workspaces.router`. **No connector router is registered.**
- `app/deps.py`: `current_user`, `admin_user`, `verified_user`, `relay_auth`, `db_dep` — the full set of auth
  dependencies available to build on; none are connector-aware (none need to be — connector authorization
  composes with `resolve_workspace_identity`/`require_role`, it does not need a new auth primitive).

**Partially implemented / adjacent precedent, not a connector model:**
- `app/email_providers.py` has a real OAuth2 refresh-token flow (Gmail, send-only scope,
  `GMAIL_TOKEN_URL`/`oauth2.googleapis.com/token`) — but this is a **single, platform-level service account**
  credential, read from environment variables (`config.py`'s `gmail_client_id`/`gmail_client_secret`/
  `gmail_refresh_token`), never stored in MongoDB, never per-user or per-workspace, never encrypted at rest by
  this codebase (trusted to the environment/secret manager it runs in). It is useful prior art for the
  *shape* of a token-exchange HTTP call in this codebase's style, but it is not a precedent for a
  multi-tenant, per-workspace connector credential store — those are different problems with different
  threat models, and P3.2.3 must not treat the Gmail flow as if it already solved this.

**Not implemented (VERIFIED, zero code found by directory/grep search of `app/`, `app/routers/`,
`scriptliv_api/tests/`):** any `Connector`/`ConnectorPermission`/`ConnectorCredential` model, any OAuth
authorization-code flow for an end-user-facing provider, any Keychain/KEK/DEK/envelope-encryption code, any
`connectors`-shaped collection, any connector-related test file. This matches P3.0's own audit
(`phase3_readiness_audit.md` line 53: "No `oauth_tokens`, `connectors`...") and P3.1's own finding — both
confirmed still true by this re-read, not just cited from memory.

**Not yet decided (carried forward, not resolved by this section):** every item in §19 above, plus the new
items 8-12 this section adds.

### 20.2 Confirmed existing architecture this milestone must build on, unchanged

Preserved verbatim, per instruction — nothing below is redesigned:
- `WorkspaceIdentity`'s typed personal/shared distinction and its canonical string
  (`"personal:<user_id>"`/`"shared:<workspace_id>"`) — P3.2.3 reuses this exact scheme for connector
  ownership (§20.3) rather than inventing a second one.
- Zero-migration personal-workspace compatibility — a personal connector's owner is the user's own
  already-resolved personal identity; no new document is ever created to represent "their personal
  workspace" itself.
- `require_role`'s ordinal rank and its personal-always-satisfies behavior, reused unmodified.
- The non-member/nonexistent-workspace indistinguishable-404 convention (§18.1), extended one hop to
  connector lookups (§20.4/§20.6): a connector's own authorization failure must be just as indistinguishable
  as a workspace's.
- Owner-only Admin grant/removal (P3.2.2 remediation) and the unconditional Owner-removal refusal — neither
  is touched; connector authorization composes on top of, never around, these.

### 20.3 Proposed connector ownership model

Each lifecycle question from the task, answered explicitly or flagged as genuinely open — none silently
decided:

- **Personal vs. shared ownership:** exactly one of the two, never both, per P3.1 §10's own rule, unchanged.
  **Recommendation:** store the connector's owner as the *same* canonical string `WorkspaceIdentity` already
  produces (`owner_canonical`), so a connector's ownership can never collide with or be mistaken for the
  wrong kind — exactly the collision-proofing `WorkspaceIdentity.canonical` already exists to provide,
  reused rather than reinvented. Additionally store `owner_kind` (`"personal"`/`"shared"`) and
  `owner_workspace_id` (`ObjectId`, null for personal) as separate, human-debuggable fields alongside the
  canonical string — a small, deliberate redundancy matching `WorkspaceIdentity`'s own choice to keep both a
  typed field and a canonical string rather than only one.
- **Multiple connectors per provider per workspace:** **recommend allowing it** (e.g. two separate Jira
  connections) — restricting to one-per-provider would need its own justification this document doesn't
  have evidence for, and over-restricting is harder to loosen later than under-restricting is to tighten.
  **Status: Requires owner approval (§19 item 8)** — not silently decided.
- **Connector identity uniqueness within a workspace:** no uniqueness constraint is proposed in P3.2.3
  itself. The natural dedup key (the external provider account/tenant id) doesn't exist until an OAuth
  callback actually completes (P3.2.5) — enforcing uniqueness now, before that key exists, would mean
  uniqueness on `(owner_canonical, provider)` alone, which directly conflicts with the "allow multiple"
  recommendation above. **Deferred to P3.2.5**, when the real dedup key exists; not resolved here.
- **Explicit workspace-identity type on the connector record:** yes — `owner_kind`/`owner_canonical` above,
  mirroring `WorkspaceIdentity` precisely, never a bare id alone.
- **Personal connectors without workspace migration:** a personal connector's `owner_canonical` is exactly
  `resolve_workspace_identity`'s own existing personal-identity output for that user — no new "personal
  workspace" document, no change to any existing collection, consistent with P3.2.1's zero-migration
  guarantee. The `connectors` collection itself is new (a net-new resource, not a retrofit onto
  `sessions`/`artifacts`/etc.), so introducing it is additive, not a migration of existing accounts.
- **Can a connector move between workspaces:** **no.** Ownership is immutable after creation — this is
  already stated in §13's existing P3.2.3 paragraph ("reassigning ownership is out of scope, an explicit
  non-goal"); this preparation confirms and carries it forward unchanged, does not reopen it.
- **What happens when a member leaves a workspace:** the connector itself is workspace-owned, not
  member-owned, so it is **never** deleted or revoked by a membership change (P3.1 §4's explicit rule,
  unchanged). What's genuinely unresolved: a **user-specific** `ConnectorPermission` grant (§20.4) naming
  that departing member by `user_id` becomes dangling — it still exists, pointing at someone no longer a
  member. **Recommendation:** delete user-specific grants for a removed member as part of `remove_member`'s
  own cleanup (role-based grants are unaffected, since they name a role, not a person). **Status: Requires
  owner approval (§19 item 9)** — not silently decided, and `remove_member` itself is not modified by this
  preparation (P3.2.2 stays closed).
- **What happens when a workspace is deleted:** **blocked, not designed here.** Workspace deletion itself is
  still an open P3.1 design question (§17 item 7 of the architecture document, unchanged) — P3.2.3 cannot
  responsibly decide what happens to a workspace's connectors when the workspace-deletion mechanism that
  would trigger it doesn't exist yet. **Status: Requires owner approval (§19 item 10)**, sequenced behind
  that still-open P3.1 decision, not resolved by this section.
- **Connector ownership distinct from the connecting user:** **yes, explicitly two different fields.**
  `owner_canonical`/`owner_kind`/`owner_workspace_id` determine *authorization* (who may configure/use this
  connector); a separate `connected_by_user_id` records *provenance only* (who actually completed the OAuth
  flow) — this extends P3.1 §4's own "connection ownership vs. execution permission are separate" principle
  one step further: ownership vs. who-clicked-connect are also separate. A Member who happens to be the
  connecting user gains no standing beyond whatever their workspace role already grants them — tested
  explicitly (§20.9).

### 20.4 Permission matrix

| Operation | Personal (the owning user) | Owner | Admin | Member | Viewer |
|---|---|---|---|---|---|
| 1. View connector metadata | Yes | Yes | Yes | Yes | Yes |
| 2. View connection status | Yes | Yes | Yes | Yes | Yes |
| 3. Use a configured connector | Yes | Yes | Yes | **Only with an explicit `ConnectorPermission` grant** | No |
| 4. Create/connect a connector | Yes | Yes | Yes | No | No |
| 5. Modify connector configuration | Yes | Yes | Yes | No | No |
| 6. Change connector permissions (grants) | Yes (N/A — no other members exist) | Yes | Yes | No | No |
| 7. Revoke a connector | Yes | Yes | Yes | No | No |
| 8. View credential metadata (expiry, linked account — never the token) | Yes | Yes | Yes | No | No |
| 9. Access decrypted credentials | **No — nobody, via any API response, ever** | No | No | No | No |
| 10. Transfer connector ownership | N/A (no concept) | **Not implemented — explicit non-goal, §20.3** | Not implemented | Not implemented | Not implemented |

**Role alone is necessary but not sufficient for operation 3.** Being a Member of the owning workspace is
required (role-governed, same as every existing check), but it does not by itself grant usage — a second,
connector-specific `ConnectorPermission` grant naming either the Member's role or their specific `user_id`
is additionally required, per P3.1 §4's explicit "ownership vs. execution permission are separate" rule.
Owner and Admin are **not** required to hold an explicit grant to use a connector they can already configure
— requiring one would be redundant with the configuration permission they already hold, and would not add a
real security boundary (an Admin could just grant themselves one anyway).

**Operations 4-7 (configure/grant/revoke) are role-governed only — never delegable via `ConnectorPermission`.**
`ConnectorPermission` governs *use* exclusively, per its own purpose statement in P3.1 §10 ("which roles/users
may *use* a given Connector"); it must never be read as a path to grant configuration-tier capability to a
Member or Viewer. A `grantee_role` value of `"owner"` or `"admin"` must be rejected at creation time (they
need no grant; permitting one would only create a confusing, meaningless no-op record) — enforced
server-side, mirroring `add_member`'s own `_GRANTABLE_ROLES` validation precedent.

**Operation 9 has no human-reachable path at any role, including Owner.** Per P3.1 §10/§11's own
non-negotiable rule, decrypted credential material is usable only internally, by the Credential Manager
process itself, to make an authenticated call on the connector's behalf — never returned by any API response
to any caller, regardless of role. This milestone (P3.2.3) has no credential to protect yet (no
`ConnectorCredential` exists until P3.2.4), but the authorization boundary is stated now so P3.2.4 builds
against an already-decided rule, not a new one invented mid-build.

**Operation 10 is excluded from every role**, symmetric with P3.2.2's own Owner-removal-of-self/ownership-
transfer non-goal — carried forward consistently, not reopened.

### 20.5 Data-model proposal

**No collection is created by this section.** Proposed shapes only, for a later, separately-authorized build:

**`connectors`**
| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `owner_canonical` | string | `"personal:<user_id>"` or `"shared:<workspace_id>"` — the one field actually queried for ownership, reusing `WorkspaceIdentity.canonical`'s exact format |
| `owner_kind` | `"personal"` \| `"shared"` | redundant with the prefix above, kept for readable queries/admin tooling, mirroring `WorkspaceIdentity`'s own choice to keep both |
| `owner_workspace_id` | ObjectId \| null | set only when `owner_kind == "shared"` |
| `owner_user_id` | string \| null | set only when `owner_kind == "personal"` |
| `provider` | string | e.g. `"jira"`, `"google_calendar"`, `"google_meet"` — no enum fixed here; validated against whatever provider set is actually built, not invented in advance |
| `connected_by_user_id` | string | provenance only (§20.3) — never used for authorization |
| `status` | `"needs_reauth"` \| `"active"` \| `"revoked"` | every connector created under P3.2.3 alone starts and stays `"needs_reauth"`, since no OAuth flow exists yet to move it to `"active"` (§20.6) |
| `created_at` | float (epoch seconds) | matching this codebase's existing timestamp convention (`time.time()`, VERIFIED in `workspaces.py`) |
| `revoked_at` | float \| null | |

No credential-shaped field (token, secret, key material) exists on this collection — that is
`ConnectorCredential`'s own, separate collection (P3.2.4), deliberately not built here, and its absence here
is itself a testable structural guard against scope creep (§20.8).

**`connector_permissions`**
| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `connector_id` | ObjectId | |
| `grantee_kind` | `"role"` \| `"user"` | |
| `grantee_role` | string \| null | set only when `grantee_kind == "role"`; must be `"member"` or `"viewer"` only — never `"admin"`/`"owner"` (§20.4) |
| `grantee_user_id` | string \| null | set only when `grantee_kind == "user"` — a named-individual grant narrower than a whole role |
| `granted_action_types` | list[string] | **placeholder shape only** — the real taxonomy depends on P3.3/P3.4's action-mapping work (e.g. `"create_jira_issue"`), not invented here (§19 item 12) |
| `granted_by_user_id` | string | |
| `created_at` | float | |

Proposed indexes (mirroring `workspace_memberships`' own unique-compound-index discipline, VERIFIED pattern
in `db.py::ensure_indexes`): a partial unique index on `(connector_id, grantee_role)` where
`grantee_kind == "role"`, and a partial unique index on `(connector_id, grantee_user_id)` where
`grantee_kind == "user"` — preventing a duplicate grant for the same role or the same named user on the same
connector, the same "fail loudly on a double-grant, not silently" discipline `add_member` already follows.

### 20.6 API contract proposal

Following the existing per-domain-router convention (one new `routers/connectors.py`, mirroring
`routers/workspaces.py`'s own shape and its `_require`-style helper exactly). **No route is created by this
section.** A single, unified `workspace_id`-optional shape is proposed throughout, reusing
`resolve_workspace_identity`'s existing "no id = personal" contract directly, rather than inventing a
separate personal-vs-shared route pair.

**The critical IDOR-prevention design point, stated once, applying to every `{connector_id}` route below:**
a connector's authorization scope is always derived from the connector's **own stored** `owner_canonical` —
looked up from the connector document itself, then resolved into a `WorkspaceIdentity` and checked via the
existing `require_role` — **never** from a client-supplied `workspace_id` query/body parameter. This is the
same discipline the task's own instruction requires ("never trust an id alone"), applied identically to every
route that takes a `connector_id`.

| Route | Auth | Role (workspace-governed) | Connector-specific check | Request | Response (success) | Errors |
|---|---|---|---|---|---|---|
| `POST /v1/connectors` | `current_user` | Admin minimum, via `resolve_workspace_identity(workspace_id)` + `require_role` | None (creation is role-only, op 4) | `{"workspace_id": str\|null, "provider": str}` | 201 `{"connector_id","provider","owner_kind","owner_workspace_id","status":"needs_reauth","created_at"}` | 401 unauthenticated; 404 not_found (non-member/nonexistent workspace, indistinguishable, §18.1); 400 invalid_provider |
| `GET /v1/connectors?workspace_id=` | `current_user` | Viewer minimum | None (op 1/2, role alone sufficient) | query param, optional | 200 `{"connectors":[{...no credential fields...}]}` | 401; 404 not_found |
| `GET /v1/connectors/{connector_id}` | `current_user` | Viewer minimum, derived from the connector's own `owner_canonical` (never a client-supplied workspace_id) | None (op 1/2) | — | 200 same shape as list item | 401; 404 not_found (nonexistent OR unauthorized, indistinguishable) |
| `PATCH /v1/connectors/{connector_id}` | `current_user` | Admin minimum, connector-derived | None beyond the role check (op 5) | provider-specific config — **no field is fixed here; this route's body schema is deferred to when a real provider integration exists to configure (§19 item 6)** | 200 updated metadata | 401; 403 (member, insufficient role — matches P3.2.2's `owner_required`-style precedent for an insider who lacks a specific capability); 404 not_found |
| `POST /v1/connectors/{connector_id}/permissions` | `current_user` | Admin minimum, connector-derived | Reject `grantee_role` ∈ {`"owner"`,`"admin"`} (§20.4) | `{"grantee_kind","grantee_role"?,"grantee_user_id"?,"granted_action_types"}` | 201 the created grant | 401; 400 invalid_grantee; 404 not_found; 409 duplicate_grant |
| `DELETE /v1/connectors/{connector_id}/permissions/{permission_id}` | `current_user` | Admin minimum, connector-derived | None | — | 204 | 401; 404 not_found (connector or permission, indistinguishable) |
| `DELETE /v1/connectors/{connector_id}` | `current_user` | Admin minimum, connector-derived | None (op 7) | — | 204; also deletes this connector's own `connector_permissions` rows (scoped narrowly to the connector's own child records, never to unrelated workspace data — distinct from the forbidden member-removal cascade, P3.1 §4) | 401; 403; 404 not_found |

**No route exists for operation 3 ("use").** There is no concrete action to perform yet — that is P3.3/P3.4's
`ActionProposal` flow. P3.2.3 instead proposes one data-layer primitive for P3.3/P3.4 to call later:
`can_use_connector(db, identity, connector, action_type) -> bool`, composing `require_role` (role-governed
floor) with a `connector_permissions` lookup (the additional grant check, §20.4) — not an HTTP route of its
own, consistent with §11's existing "no `ActionProposal`/approval routes in P3.2's own scope" statement.

**No route exists for operations 8-9.** No `ConnectorCredential` exists in P3.2.3 (P3.2.4). Once it does,
operation 8 (credential metadata — expiry, linked account, never the token) would be an Admin+-gated field on
the `GET /v1/connectors/{id}` response; operation 9 gets no route at any role, ever, per §20.4.

**No route exists for operation 10** (ownership transfer) — explicit non-goal, §20.3/§20.4.

**Idempotency:** `POST /v1/connectors` is **not** idempotent in this proposal — each call creates a new
connector row, the same disclosed non-goal `create_shared_workspace` already carries (no request-level
idempotency key exists in that data model either, per §13's own acceptance note) — not silently assumed
otherwise. `DELETE` routes are naturally idempotent in effect (a second call on an already-revoked or
nonexistent target returns 404), matching `remove_member`'s own True/False-then-404 pattern exactly.

**Open design question this section does not resolve (§19 item 11):** whether this router should be
registered now, with every connector permanently `"needs_reauth"` until P3.2.5's OAuth callback exists to
activate one, or deferred entirely until P3.2.5 gives it something real to create. **Recommendation:** build
it now — the milestone's own stated objective is "establish the connector ownership and permission
foundation," and every authorization rule above (§20.4) is fully testable without a connector ever reaching
`"active"` status. This is a recommendation, not a decision already made.

### 20.7 Credential security boundaries

**Nothing here is implemented; P3.2.4 remains the milestone that builds real encryption.** This section
states how P3.2.3's ownership model must interface with the already-approved P3.1 §11 / P3.2 §5 credential
design, so P3.2.4 is not designed twice or inconsistently later.

- **Which service may decrypt credentials:** only the future Credential Manager module (P3.2.4/P3.2.5) —
  never a connector-router handler directly, never an ordinary request path. This is a process-internal
  capability, not an API-reachable one, per P3.1 §10/§11, unchanged.
- **Can ordinary users ever retrieve plaintext credentials:** **no, not even the connector's own owner**, via
  any API response, at any role — restated from §20.4 operation 9, the one absolute rule this entire design
  exists to protect.
- **How workspace authorization is checked before connector execution:** `can_use_connector` (§20.6) must be
  called and must pass *before* the future Credential Manager is ever asked to decrypt anything — ownership
  resolution (§20.3) and role/grant checking (§20.4) are prerequisites to decryption, not parallel or
  optional steps. P3.3/P3.4's execution path must call this in that order, not assume a connector existing is
  itself sufficient.
- **How revocation affects encrypted credentials:** per P3.1 §11/P3.2 §5, unchanged — revocation (operation
  7, Admin+ only) must delete the `ConnectorCredential`'s encrypted material immediately and irreversibly,
  once that collection exists (P3.2.4). P3.2.3's own `DELETE /v1/connectors/{id}` sets `status: "revoked"`
  today, with no credential to delete yet — this section flags, for P3.2.4, that the same endpoint's future
  behavior must extend to include that deletion, not replace or redesign the ownership-level revocation
  check already proposed here.
- **How credential ownership is validated:** identically to connector ownership (§20.3) — a
  `ConnectorCredential` (P3.2.4) belongs to exactly one `Connector`, which already carries `owner_canonical`;
  no separate ownership concept is introduced for the credential itself.
- **How cross-workspace credential access is prevented:** by the same IDOR-safe, connector-derived-identity
  lookup already specified for every `{connector_id}` route in §20.6 — a credential is never reachable except
  through its owning connector, and that connector's ownership is never resolved from client input.

### 20.8 Security threat analysis

- **IDOR via `connector_id`:** a member of Workspace A supplies Workspace B's real `connector_id` to any
  `{connector_id}` route. **Mitigation:** ownership is always derived from the connector's own stored
  `owner_canonical` (§20.6), never from a client-supplied `workspace_id` — tested explicitly (§20.9).
- **Cross-workspace enumeration via the list route:** `GET /v1/connectors` without proper scoping could leak
  the existence of another workspace's connectors. **Mitigation:** the query is always filtered by the
  caller's own resolved identity, never a global scan or a client-supplied filter beyond their own scope.
- **Privilege escalation via a permission grant:** a `grantee_role` of `"owner"`/`"admin"` on a
  `ConnectorPermission` would be a meaningless no-op at best and a confusing escalation vector at worst.
  **Mitigation:** rejected server-side at grant-creation time (§20.4/§20.6), mirroring `add_member`'s
  `_GRANTABLE_ROLES` precedent.
- **Confused deputy via `connected_by_user_id`:** treating "who connected this" as an implicit grant would
  let a Member who happens to click "connect" gain standing beyond their workspace role. **Mitigation:**
  `connected_by_user_id` is provenance-only by design (§20.3), never read by any authorization check — tested
  explicitly (§20.9).
- **Metadata leakage via error responses:** a 404 for an unauthorized connector lookup must never reveal
  provider, owner, or any other hint, matching the existing `_not_found()` convention's plain, generic body.
- **Permission-grant tampering by a non-Admin:** calling the grant-management routes directly (bypassing any
  UI) must receive the same role check as every other Admin-gated route — no separate, weaker path.
- **Dangling grants after member removal:** a user-specific grant naming a since-removed member is a real,
  flagged risk (§20.3) — not yet resolved (§19 item 9), explicitly called out rather than silently left open.
- **Concurrent permission changes:** two near-simultaneous grants for the same `(connector_id, grantee)` pair
  — resolved by the same unique-index-based dedup discipline `workspace_memberships` already uses
  successfully (one `DuplicateKeyError`, no transaction invented), not a new concurrency primitive.

### 20.9 Detailed test plan

Every test below demonstrates server-side enforcement by calling the HTTP layer as a real, authenticated
caller and asserting the response code/body — never asserting against client-side state, matching
`test_workspaces_api.py`'s own established pattern. Positive and negative cases for every proposed route:

- **Personal connector isolation:** user A's personal connector is invisible/inaccessible (404) to user B on
  every route (`GET` list/detail, `PATCH`, `DELETE`, permission grant/revoke).
- **Shared workspace connector isolation:** a Workspace A connector is invisible/inaccessible to a real
  member of Workspace B.
- **Cross-workspace IDOR:** a genuine Admin of Workspace B supplies Workspace A's real `connector_id` —
  must 404 on every route, never partially succeed.
- **Non-member access:** a non-member of the owning workspace gets 404 on every connector route, including
  the permission sub-routes.
- **Viewer restrictions:** a Viewer can `GET` (list/detail, op 1/2) but gets 403/404 (per the existing
  insider-vs-outsider distinction, §18/P3.2.2 precedent) on `POST`/`PATCH`/`DELETE`/permission routes;
  `can_use_connector` is always `False` for a Viewer regardless of any grant.
- **Member usage permissions:** a Member with a matching role- or user-grant can use (via
  `can_use_connector`); a Member with no grant cannot; a Member with a grant for the wrong
  `granted_action_types` cannot use that specific action type.
- **Admin configuration permissions:** an Admin can create/configure/revoke/grant without needing any
  `ConnectorPermission` of their own.
- **Owner-only operations:** this milestone introduces **no new Owner-exclusive connector operation** beyond
  what Admin already can do — the one thing that would be Owner-exclusive (ownership transfer) is excluded
  entirely (§20.4). Tested explicitly as a deliberate symmetry, not an oversight: every Admin-permitted
  connector operation succeeds identically for the Owner.
- **Unauthorized revocation:** a Member/Viewer's `DELETE` attempt is refused (403/404 per role) and the
  connector remains `"active"`/unchanged afterward.
- **Credential metadata leakage:** every `GET` response (list and detail) is asserted, structurally, to
  contain no field name containing `"token"`, `"secret"`, or `"key"` — the same discipline `test_api.py`
  already uses for `pwhash`/`pwv` absence.
- **Plaintext credential exposure:** N/A at this milestone (no `ConnectorCredential` exists) — a structural
  test instead asserts the `connectors` collection schema itself has no credential-shaped field, as a guard
  against scope creep into P3.2.4 during implementation.
- **Workspace membership removal:** removing a Member does not delete or revoke the workspace's connectors
  (tested directly); whether that Member's own user-specific grant is cleaned up is tested according to
  whichever way §19 item 9 resolves — the test's expected outcome is tied to that decision, not assumed.
- **Connector ownership consistency:** `owner_kind`/`owner_canonical`/`owner_workspace_id`/`owner_user_id`
  never change across any other connector operation (create, configure, grant, revoke) — asserted directly
  after each one.
- **Duplicate connector handling:** creating two connectors for the same provider in the same workspace
  succeeds, per the "allow multiple" recommendation (§20.3) — this test's expected status flips to 409 if
  §19 item 8 resolves the other way; explicitly noted as decision-dependent, not hidden.
- **Concurrent permission changes:** two near-simultaneous grant requests for the same `(connector_id,
  grantee)` pair — exactly one succeeds, the other receives 409, mirroring `workspace_memberships`' own
  proven unique-index behavior.

### 20.10 Dependencies and acceptance criteria

**Dependencies:** P3.2.1 (identity resolution) and P3.2.2 (role authorization), both accepted — reused
unmodified, never reopened. No dependency on P3.2.4/P3.2.5 for the ownership/permission model itself; a
connector can be fully authorization-tested while permanently `"needs_reauth"` (§20.6).

**Proposed acceptance criteria**, extending P3.2 §15's existing list (criteria 6-7, already named there) with
connector-specific detail, not a new numbering scheme:
- Criterion 6 (personal connections cannot automatically become workspace connections): a connector's
  `owner_canonical` is immutable after creation, proven by a direct test, not just asserted in this document.
- Criterion 7 (workspace connections have explicit access permissions): a Member's usage is denied absent an
  explicit `ConnectorPermission` grant; granted, it succeeds; revoked, it is denied again.
- **(New, specific to P3.2.3)** Every connector-by-id lookup re-derives its authorization scope from the
  connector's own stored ownership, never from a client-supplied `workspace_id` — proven by the IDOR test
  set (§20.9), extending criterion 16's existing "forgot to add the check" negative-test spirit to
  connectors specifically.
- **(New)** A `ConnectorPermission` grant can never name `"owner"` or `"admin"` as `grantee_role` — proven by
  a direct negative test, not just the data-model table (§20.5) describing the intent.
- **(New)** No field on the `connectors` collection or its API responses ever contains credential material —
  proven structurally (§20.9), not just by the absence of a `ConnectorCredential` collection.

### 20.11 Explicit unresolved owner decisions (summary, full detail in §20.3/§20.5/§20.6, added to §19 above)

1. Multiple connectors per provider per workspace — recommend allow (§19 item 8).
2. Dangling `ConnectorPermission` cleanup on member removal — recommend auto-delete user-specific grants
   (§19 item 9).
3. Workspace-deletion's effect on its connectors — blocked on P3.1's own still-open workspace-deletion
   design question (§19 item 10).
4. Build the connector router now (permanently `needs_reauth` until P3.2.5) vs. defer it entirely to P3.2.5
   — recommend build now (§19 item 11).
5. The real `granted_action_types` taxonomy — deferred to P3.3/P3.4 (§19 item 12).
6. `PATCH /v1/connectors/{id}`'s exact configuration body schema — no concrete fields exist without a real
   provider integration; the route is proposed, its body is not (§20.6).

### 20.12 Explicit exclusions from P3.2.3

Per the task's own scope boundary, restated here so this document carries the same boundary its own
milestone table (§13) already implies: P3.2.3 does **not** include `ConnectorCredential` or any encrypted
credential storage (P3.2.4); the OAuth authorization-code flow, PKCE, `state` handling, or token
exchange/refresh (P3.2.5); the full §12 security-hardening regression pass (P3.2.6); Google Meet, Google
Calendar, or Jira integration specifics (each its own future milestone, P3.1 §6-§8); any external API call of
any kind; any provider webhook or polling implementation; and no billing, Cashfree, or Stripe change of any
kind — those remain entirely out of this milestone's scope, unchanged by this preparation.

### 20.13 Finalized decision analysis — the five outstanding P3.2.3 decisions (2026-12-12)

**This subsection refines, not duplicates, the recommendations already stated in §20.3/§20.5/§20.6/§20.11 —
it adds the deeper evaluation and the formal decision record those subsections pointed at but did not yet
spell out in full. No recommendation below changes what §20.3-§20.11 already said; where this subsection
goes further (the action taxonomy, §20.13.5) it is new detail, not a revision.** Every status below was
originally recorded as `PROPOSED` by the task that wrote this subsection, which marked nothing
`OWNER APPROVED` itself. **Update 2026-12-12, same day, separate exchange:** the owner explicitly approved
D1, D2, D4, and D5 as recommended below — each table's own `Owner approval status` row now reads **OWNER
APPROVED (2026-12-12)**, updated in place rather than left stale beside a contradicting note. **D3 is
unaffected by this approval and remains BLOCKED** — the owner's "I approve" was confirmed, in a direct
follow-up question, to cover D1/D2/D4/D5 only, explicitly excluding any authorization to begin P3.2.3
implementation itself (§20.14).

#### 20.13.1 Decision 1 — Multiple connectors per provider

| Field | Value |
|---|---|
| Decision ID | P3.2.3-D1 |
| Original question | §19 item 8 / §20.3: may a workspace hold more than one connector for the same provider? |
| Recommended answer | Allow multiple. Each connector is its own document with its own `_id`; nothing in the data model (§20.5) restricts count per provider. |
| Alternative considered | Restrict to one connector per `(owner_canonical, provider)` pair — rejected as the default: no evidence this product needs the restriction, and a restriction is harder to lift later (existing data would need reconciling) than it is to add later (a new unique index can be introduced once a real duplicate-prevention need appears) |
| Security implications | None distinct from a single connector — each connector is independently owned, independently authorized (§20.4), independently revocable. Allowing more than one does not weaken isolation between them. |
| Data-model implications | None beyond §20.5 as already proposed — no new field needed to "allow" multiple; the absence of a restricting index is itself the permissive default. |
| Dependencies | None on P3.2.4/P3.2.5. The real per-provider-account dedup key (an external account/tenant id) does not exist until OAuth connects (P3.2.5) — see §20.3's own deferral. |
| Blocks P3.2.3 implementation? | No. P3.2.3 can be fully built, authorized, and tested with this question answered either way, since no uniqueness constraint is enforced in this milestone regardless of the answer. |
| Owner approval status | **OWNER APPROVED (2026-12-12)** |

**Duplicate-connection handling:** since no uniqueness constraint exists yet, two connect attempts for the
same provider simply produce two independent connector rows — this is not a "duplicate" in the sense
`add_member`'s `DuplicateKeyError` handling means (there, the pair being duplicated, `(workspace_id,
user_id)`, is the whole identity; here, no equivalent identity exists until an external account id does).
**Recommendation: no duplicate-rejection logic in P3.2.3** — premature without the real dedup key, and
rejecting on `(owner_canonical, provider)` alone would silently become Decision 1's restrictive alternative
by accident, not by explicit choice.

**Connector naming and identification:** `provider` alone is not sufficient to tell two of a workspace's
Jira connectors apart in a UI. **Recommendation (new, not yet in §20.5):** add an optional, user-supplied
`display_name` field (string, defaulting to the provider name if omitted) — purely cosmetic, never used in
any authorization or uniqueness check, so it does not reopen or complicate §20.5's existing proposed schema.

**Future OAuth account selection:** once P3.2.5 exists, connecting a second Jira account must let the user
choose "add a new connection" vs. "re-authorize this existing one" — a UX/flow detail for P3.2.5 to design,
not decided here; flagged so P3.2.5 does not have to rediscover this question from scratch.

**Credential isolation:** each connector has its own future `ConnectorCredential` (P3.2.4, one-to-one per
§20.5/P3.1 §10) — multiple connectors for the same provider means multiple, fully independent encrypted
credentials, never a shared or reused DEK. Revoking one never affects the other. No new isolation mechanism
is needed beyond what P3.2.4 already specifies per-connector.

#### 20.13.2 Decision 2 — Dangling grants after member removal

| Field | Value |
|---|---|
| Decision ID | P3.2.3-D2 |
| Original question | §19 item 9 / §20.3: should a removed member's user-specific `ConnectorPermission` grants be cleaned up? |
| Recommended answer | Invalidate (delete) the removed member's own user-specific grants immediately as part of membership removal. Role-based grants are unaffected (they name a role, not a person, so removing one person from that role changes nothing about the grant itself). Connector ownership and any future credential are never touched by this. |
| Alternative considered | Leave dangling grants in place, inert — rejected: an inert grant is a latent risk if that same `user_id` is ever reused or if the grant is read by code that forgets to re-check current membership; deleting it outright is simpler to reason about and matches this codebase's own "fail loudly / leave nothing ambiguous" style (e.g. `add_member`'s own uncaught `DuplicateKeyError`) |
| Security implications | **Immediate loss of access is the primary security property this decision protects.** A removed member must not retain a usable grant for even one request after removal — the recommended cleanup makes that true by removing the grant record itself, not merely by relying on `require_role` to reject them (which it already would, via the membership check, but a belt-and-suspenders removal of the now-meaningless grant record avoids any future code path that might check the grant table without also re-checking live membership). |
| Data-model implications | None to `connectors` or `connector_permissions`'s own shape (§20.5) — this is a behavioral rule about when a `connector_permissions` row is deleted, not a new field. |
| Dependencies | Couples to `remove_member` (`app/workspaces.py`, P3.2.2, **already accepted and closed**). Implementing this cleanup means adding a call from the membership-removal path into a new, P3.2.3-owned function (e.g. `invalidate_connector_grants_for_user(db, workspace_id, user_id)`) — **this is a new addition at `remove_member`'s call site when P3.2.3 is eventually implemented, not a redesign of `remove_member` itself or of any P3.2.2-accepted behavior.** Flagged explicitly here because the task that authorized this preparation requires preserving the P3.2.2 acceptance record — this decision does not reopen it, but implementing it will touch code adjacent to it, and that should be visible now, not discovered during implementation. |
| Blocks P3.2.3 implementation? | No. The `connectors`/`connector_permissions` collections and their own authorization logic do not require this cleanup hook to exist or be tested independently — it can be added as a small, separate, explicitly-reviewed addition within the same milestone once implementation is authorized. |
| Owner approval status | **OWNER APPROVED (2026-12-12)** |

**Grant cleanup versus revocation:** cleanup (deleting the now-meaningless grant row) is distinct from
connector revocation (operation 7, §20.4) — removing a member's grant never revokes the connector itself,
and revoking a connector is unrelated to any specific member's grant. These are two independent lifecycles,
not two names for the same action.

**Audit-history preservation:** deleting a `connector_permissions` row is **not** the same as deleting an
audit record — no audit trail of grants currently exists in the P3.2.3 data model (§20.5 proposes no
`granted_at`/`revoked_at` history table, only the live grant). **Open gap, flagged, not resolved here:** if
"who could use this connector, and when" needs to survive past the grant's own deletion for compliance
purposes, that needs its own append-only record (mirroring `ExternalActionAudit`'s own P3.1 §10 design
principle) — not decided in this task, noted as a question for whoever next extends this data model.

**Race conditions with ongoing connector execution:** P3.2.3 has no execution path (§20.6 — "use" has no
route yet, only the `can_use_connector` primitive for P3.3/P3.4 to call). Because no execution is in flight
at this milestone, there is no race to resolve *now* — but the recommendation for P3.3/P3.4 is that
`can_use_connector` must be re-checked at execution time, not only at proposal time, which is already P3.1
§9's own "revoked permissions must block future execution" rule, extended to grants, not a new rule invented
here.

**Rejoining members and whether permissions should be restored:** **not restored automatically.** If a
removed member rejoins (via `add_member` again), they get whatever their new membership's role grants by
default — any previously-deleted user-specific `ConnectorPermission` must be re-granted explicitly by an
Admin/Owner, the same way their workspace membership itself had to be re-granted. Automatic restoration would
mean a stale, pre-removal grant silently reactivating without anyone deciding that was correct for the
*new* membership — rejected as a silent, surprising behavior.

#### 20.13.3 Decision 3 — Workspace deletion

| Field | Value |
|---|---|
| Decision ID | P3.2.3-D3 |
| Original question | §19 item 10 / §20.3: what happens to a workspace's connectors when the workspace itself is deleted? |
| Recommended answer | **Defer entirely.** No connector-deletion or credential-destruction behavior is designed or built for workspace deletion in P3.2.3. This is not a gap in this preparation — it is a direct, correct consequence of workspace deletion itself not existing yet (P3.1 §17 item 7, still open, not touched by this task). |
| Alternative considered | Designing a provisional cascade-delete-connectors-on-workspace-delete behavior now, ready to activate whenever workspace deletion ships — rejected: this would mean guessing at a mechanism (hard delete? soft delete/revoke-only? grace period?) that P3.1 §17 item 7 explicitly reserves for its own, separate design pass; a provisional answer risks becoming the de facto answer by inertia rather than by deliberate decision. |
| Security implications | **The real risk is accidental orphaning or cross-workspace reassignment, not premature deletion** — per the task's own framing. Because no workspace-deletion mechanism exists, no connector can currently become orphaned or be reassigned across workspaces as a side effect of anything P3.2.3 builds; ownership immutability (§20.3/Decision-irrelevant-here) already prevents reassignment independent of this decision. |
| Data-model implications | None. No field is added or reserved for this in `connectors`/`connector_permissions` (§20.5) — adding a speculative field for an undesigned lifecycle would itself be the kind of silent assumption this task instructs against. |
| Dependencies | **Blocked on P3.1 §17 item 7** (workspace-deletion lifecycle, unresolved) — this decision cannot be finalized independently of that one; it is not a P3.2.3-local question. |
| Audit requirements | Whatever P3.1 §17 item 7 eventually decides for workspace deletion generally should also state what happens to `ExternalActionAudit`-style records (once they exist, P3.4) tied to a deleted workspace's connectors — flagged as a dependency of that future decision, not answered here. |
| Recovery and administrative controls | Not designed — contingent on whatever workspace-deletion mechanism P3.1 §17 item 7 eventually specifies (e.g. a grace period, a soft-delete/restore window). P3.2.3 proposes none of its own. |
| Blocks P3.2.3 implementation? | No. P3.2.3's own collections, authorization checks, and tests (§20.4/§20.9) do not require workspace deletion to exist or be exercised — they are fully testable against workspaces that are only ever created, never deleted, within this milestone's own test scope. |
| Owner approval status | **BLOCKED** (on P3.1 §17 item 7, external to this document's own authority to resolve) |

#### 20.13.4 Decision 4 — Connector router timing

| Field | Value |
|---|---|
| Decision ID | P3.2.3-D4 |
| Original question | §19 item 11 / §20.6: build the connector ownership/permission API now, or defer the router entirely to P3.2.5? |
| Recommended answer | Build the connector ownership and permission API (§20.6's routes) in P3.2.3. Keep provider-specific OAuth flows (§4/P3.2.5), encrypted credential storage (P3.2.4), and any real external call strictly out of this milestone. |
| Alternative considered | Defer the router entirely to P3.2.5, building only the data layer in P3.2.3 (the same split P3.2.1 used, data-layer-only, no router that milestone) — a legitimate, more conservative alternative; rejected as the *recommendation* (not as unreasonable) because the ownership/permission logic (§20.3/§20.4) is independently meaningful and independently testable without any OAuth flow behind it, matching this milestone's own stated objective of establishing "the connector ownership and permission foundation" literally, not partially. |
| Security implications | None — every authorization rule in §20.4 is enforced identically whether or not the router exists yet; building the router earlier does not weaken anything, since no credential exists for it to expose prematurely (§20.7's boundaries hold regardless of router timing). |
| Data-model implications | None distinct from §20.5 — the router is a thin HTTP translation layer (per this codebase's own established convention, `routers/workspaces.py`'s own docstring) over the same collections regardless of when it ships. |
| Dependencies | None on P3.2.4/P3.2.5 for the router to exist and be tested — every connector it creates simply starts and stays `"needs_reauth"` (§20.5/§20.6) until P3.2.5 adds the one thing that can ever move it to `"active"`. |
| Blocks P3.2.3 implementation? | No — but it determines P3.2.3's exact deliverable shape. Confirming this answer before implementation starts avoids building the router, then being told afterward it should have been deferred (or vice versa). |
| Owner approval status | **OWNER APPROVED (2026-12-12)** |

**Can the P3.2.3 API be implemented and tested without real provider credentials or OAuth callbacks:**
**yes, completely.** Every route in §20.6 (`POST/GET /v1/connectors`, `GET/PATCH/DELETE
/v1/connectors/{id}`, the permission sub-routes) operates purely on `owner_canonical`/`status`/role/grant
data — none of it calls an external provider, exchanges a code, or touches a token. The full §20.9 test plan
(isolation, IDOR, role/grant enforcement, metadata-leakage structural checks) requires zero real provider
sandbox access, consistent with this task's own instruction to separate metadata/permission operations from
actual provider connectivity.

**The separation, stated once, plainly:** `connectors`/`connector_permissions` (ownership, visibility,
role/grant authorization) is a complete, self-contained, testable system **today** on paper; `provider
connectivity` (OAuth, token exchange, encrypted storage, real API calls) is a different system that reads
from the first one (via `owner_canonical` and `can_use_connector`) but does not need to exist for the first
one to be correct. P3.2.3 builds only the first; P3.2.4/P3.2.5 build the second, unchanged from §20.12's
existing exclusions.

#### 20.13.5 Decision 5 — `granted_action_types` taxonomy

| Field | Value |
|---|---|
| Decision ID | P3.2.3-D5 |
| Original question | §19 item 12 / §20.5: what values may `granted_action_types` actually hold? |
| Recommended answer | A small, explicit, allowlisted set of generic (provider-agnostic) categories — see the proposed taxonomy below — validated server-side against a fixed registry; any value outside the registry is rejected (mirroring `add_member`'s own `_GRANTABLE_ROLES` rejection pattern), never silently accepted or silently ignored. |
| Alternative considered | Provider-specific action strings from day one (e.g. `"jira.create_issue"`) — rejected as the *starting* granularity: no provider integration exists yet (P3.2.3 excludes it, §20.12), so naming provider-specific actions now would be inventing P3.3/P3.4's own mapping work prematurely; a free-text/unvalidated string — rejected outright, directly contradicts the task's own "reject unknown action types by default" and "avoid unrestricted wildcard grants" instructions. |
| Security implications | **This is the one place a Member's usage grant could silently become too broad if done wrong.** An allowlist with no wildcard and a hard rejection of unknown values is the containment: a grant can never accidentally cover more than the taxonomy's own fixed vocabulary describes, and a future provider-specific action can only be *added* to the allowlist deliberately, never inferred from an arbitrary string a caller supplied. |
| Data-model implications | `granted_action_types: list[string]` (§20.5) is unchanged in shape; this decision only constrains which strings are valid members of that list, enforced in the (future) `add_member`-style validation function for `connector_permissions`, not a schema change. |
| Dependencies | None on P3.2.4/P3.2.5 for the generic categories below to exist and be validated. Provider-specific extensions (see below) depend on whichever milestone builds that provider's real action mapping (P3.3/P3.4) — they are additive to this registry, not a precondition for it. |
| Blocks P3.2.3 implementation? | No — the generic taxonomy below is sufficient to build and test `connector_permissions`' own validation now; it does not need a real provider to exist first. |
| Owner approval status | **OWNER APPROVED (2026-12-12)** |

**Proposed initial taxonomy (generic, provider-agnostic, additive):**

| Category | Meaning | Example future use | Grantable to Member via a role/user grant? |
|---|---|---|---|
| `read` | Use the connector to read already-existing provider data (e.g. list calendar events) — distinct from operations 1/2 (viewing the *Connector record itself*, always role-only, §20.4) | List upcoming Google Calendar events | Yes |
| `create` | Create a new object at the provider | Create a Jira issue from an `action_items` draft | Yes |
| `update` | Modify an existing object at the provider that ScriptLiv itself previously created | Update a previously-created Jira issue (not yet in scope per P3.1 §8's own "create-only for v1" rule — the taxonomy slot exists even though P3.1 has already deferred using it) | Yes |
| `delete` | Delete/remove an object at the provider | Not currently planned for any P3.1-approved connector; reserved so a future provider needing it does not require a taxonomy change, only a grant | Yes, but recommend Admin+-only in practice until a real need is approved (not enforced structurally — a policy note, not a code constraint, since no provider uses this yet) |
| `privileged` | A reserved category for any provider capability unusually sensitive relative to the above (e.g. a bulk operation, an admin-scoped API call) | None planned; exists so a future provider's genuinely higher-risk capability has somewhere explicit to go, rather than being quietly folded into `create`/`update` | **No — structurally excluded from any role/user grant.** A `privileged` action type must remain Owner/Admin-only regardless of any `ConnectorPermission` grant naming a Member — enforced the same way `grantee_role` can never be `"owner"`/`"admin"` (§20.4), extended to this category |

**Future providers extend the taxonomy safely by:** adding a new, explicit, dot-namespaced entry scoped to
a specific provider (e.g. `"jira.transition_issue"`) to the same fixed allowlist, at the time that
provider's real action mapping is built (P3.3/P3.4) — never by a caller supplying an arbitrary string, and
never by widening one of the five generic categories' own meaning after the fact. Each new entry is reviewed
and added deliberately, the same discipline this codebase already applies to `_GRANTABLE_ROLES`/
`_ROLE_RANK` — a small, explicit, versioned set, not an open vocabulary.

### 20.14 P3.2.3 readiness assessment

**Classification at first writing: 2 — Ready after specific owner decisions.**

**Update 2026-12-12 (same day, after the owner's approval recorded in §20.13): Classification 1 — Ready for
implementation authorization.** D1, D2, D4, and D5 are now `OWNER APPROVED`; D3 remains correctly deferred,
not a gate (see below) — every decision this milestone's own plan needed resolved before implementation
could reasonably be authorized is now resolved. **This reclassification records that P3.2.3 has reached the
point where a separate implementation-authorization request would be the next appropriate step — it is not
itself that authorization.** The owner's "I approve," confirmed by direct follow-up to cover exactly D1,
D2, D4, D5, explicitly did not extend to authorizing implementation (§20.13's own update note). **P3.2.3
implementation remains NOT authorized by this document, as of this update.**

**Why classification 1 now, not still 2:** the original rationale for classification 2 was that D1, D2, D4,
D5 were "genuine policy choices this document can recommend, not finalize." They are no longer unfinalized
— each carries an explicit `OWNER APPROVED (2026-12-12)` status in its own table (§20.13.1/.2/.4/.5). Nothing
remaining is a policy choice still awaiting a decision; what remains is the separate, distinct act of
authorizing the build itself, which classification 1 anticipates rather than grants.

**Why not classification 3 (blocked by architectural dependencies):** unchanged from the original reasoning
— D3 (workspace deletion) is blocked on a *different* milestone's open question (P3.1 §17 item 7), not on
anything P3.2.3 itself needs resolved first, and does not block P3.2.3's own implementation since workspace
deletion itself doesn't exist for P3.2.3 to need to react to.

**Exact prerequisites for implementation authorization, updated:**
1. ~~Owner confirms or redirects D1~~ — **done: OWNER APPROVED (2026-12-12), allow multiple.**
2. ~~Owner confirms or redirects D2~~ — **done: OWNER APPROVED (2026-12-12), auto-delete**, with the
   `remove_member`-call-site dependency (§20.13.2) still standing as an implementation note, not a blocker.
3. ~~Owner confirms or redirects D4~~ — **done: OWNER APPROVED (2026-12-12), build the router now.**
4. ~~Owner confirms or redirects D5~~ — **done: OWNER APPROVED (2026-12-12), the five generic categories.**
5. D3 (workspace deletion) requires no owner action to proceed with P3.2.3 — correctly deferred, not a
   gate, per §20.13.3; remains tracked under P3.1 §17 item 7 for whenever that milestone resolves.
6. **Still outstanding, the only remaining prerequisite:** a separate, explicit "authorize P3.2.3
   implementation" go-ahead, distinct from approving the decisions above — the same two-step discipline
   (plan/decisions approved ≠ implementation authorized) already applied to every P3.2.x milestone so far
   (§13's own acceptance records). Approving D1/D2/D4/D5 does not supply this; it was explicitly withheld.

### 20.15 P3.2.3 implementation record (2026-12-12)

**Authorized and implemented, this update.** Prerequisite 6 above (a separate, explicit implementation
go-ahead) was given directly, scoped to P3.2.3 only — not P3.2.4/P3.2.5/P3.2.6. This subsection records what
was actually built, against D1/D2/D4/D5 exactly as approved (§20.13); D3 remains untouched and BLOCKED.

**Files added:** `app/connectors.py` (data layer: ownership resolution, `require_role`/`WorkspaceAccessDenied`
reused unmodified from `app/workspaces.py`; `can_use_connector`, `create_connector`, `grant_permission`,
`revoke_permission`, `revoke_connector`, `update_display_name`, `invalidate_connector_grants_for_member`,
`remove_member_and_invalidate_connector_grants`); `app/routers/connectors.py` (the six routes below);
`tests/test_connectors.py` (34 data-layer tests); `tests/test_connectors_api.py` (21 router-level tests).

**Files modified, minimally, in each case exactly one authorized touch-point:** `app/db.py` (two new
collections' indexes, no index touched or removed); `app/main.py` (one import, one router registration);
`app/routers/workspaces.py` (D2's own authorized extension — one new import, one function call swapped from
`ws.remove_member` to `conn.remove_member_and_invalidate_connector_grants`, same return type, same two
existing `except` clauses unchanged and still correct, since that function calls `remove_member` internally
and lets its exceptions propagate unmodified). `app/workspaces.py` itself: **zero lines changed** —
P3.2.2 is not reopened.

**Data model, exactly as proposed in §20.5, with one disclosed judgment call:** `connectors` (`owner_canonical`/
`owner_kind`/`owner_workspace_id`/`owner_user_id`/`provider`/`display_name`/`connected_by_user_id`/`status`/
`created_at`/`revoked_at`) and `connector_permissions` (`connector_id`/`grantee_kind`/`grantee_role`/
`grantee_user_id`/`granted_action_types`/`granted_by_user_id`/`created_at`). **Judgment call, not silently
buried:** `provider` has no fixed enum — §20.5 itself said "no enum fixed here... not invented in advance",
and no provider integration is authorized yet to derive one from. It is validated only as a non-empty
string (1-60 chars). A real provider allowlist is deferred to whichever milestone adds real provider
integrations (P3.2.5+) — this is a data-shape choice, not a permission grant, and does not widen any
authorization boundary.

**Ownership enforcement:** every `{connector_id}` route resolves authorization via
`get_connector_for_caller`, which derives the owning identity from the connector's OWN persisted
`owner_kind`/`owner_workspace_id`/`owner_user_id` fields — never a client-supplied `workspace_id`. A
critical, explicitly-tested defense: for a PERSONAL connector, `resolve_connector_owner_identity` checks
`caller_user_id == connector["owner_user_id"]` itself, BEFORE constructing a personal `WorkspaceIdentity` —
`require_role`'s personal branch trusts `identity.is_personal` unconditionally by its own existing design
(valid only because P3.2.1 never looks up a personal identity by id), which does not hold automatically when
an identity is reconstructed from a stored connector document instead of a fresh auth check. Skipping this
one check would have been a complete cross-user bypass for every personal connector; it is covered by
`test_personal_connector_isolation_a_different_user_cannot_access_it` and its HTTP-level equivalent.

**Permission enforcement:** role-governed operations (create/configure/grant/revoke, matrix ops 4-7) use
`require_role` directly, Admin minimum, no grant ever required. The "use" primitive (`can_use_connector`,
no HTTP route — none is proposed for it, §20.6) requires Owner/Admin by role alone, or a Member with a live
`connector_permissions` grant (role- or user-scoped) naming the exact `action_type` requested — never a
client-supplied category, always the real stored grant. `action_type` values outside
`{read, create, update, delete, privileged}` are rejected (return `False`), never a permissive fallback.
`"privileged"` is structurally excluded from every grant at creation time (`ConnectorGrantInvalid`) and from
every Member's use-check, regardless of any grant that might otherwise claim to cover it.

**D2 cleanup behavior:** `remove_member_and_invalidate_connector_grants` calls the unmodified
`remove_member`; cleanup (`invalidate_connector_grants_for_member`, scoped to the exact `(workspace_id,
user_id)` pair via a `connector_id IN [...]` lookup first) runs ONLY if `remove_member` returned `True`
without raising. A raise (`WorkspaceOwnerRemovalRefused`/`WorkspaceRemovalNotAllowed`) or a `False` result
skips cleanup entirely. Idempotent (a second cleanup call deletes 0 more, never errors — tested). A cleanup
failure is caught, logged (`scriptliv.workspaces` logger, event tag `connector_grant_cleanup_failed`, with
`workspace_id`/`user_id`/exception TYPE only — never grant content) and swallowed: the function still
returns `True`, since membership removal already succeeded and there is no mechanism to undo it. Tested:
successful cleanup, isolation from other members' and other workspaces' grants, role-grant preservation,
connector/ownership preservation, repeated-cleanup safety, skip-on-raise, skip-on-no-op, and the
failure-is-logged-not-swallowed-silently case (`caplog`-based).

**API endpoints (all under `/v1/connectors`, `current_user`-authenticated, 401 otherwise):**

| Method | Path | Min role | Notes |
|---|---|---|---|
| POST | `/v1/connectors` | Admin (via resolved `workspace_id`, optional → personal) | body: `workspace_id?`, `provider`, `display_name?` |
| GET | `/v1/connectors` | Viewer | query: `workspace_id?` |
| GET | `/v1/connectors/{id}` | Viewer | ownership derived from the connector itself |
| PATCH | `/v1/connectors/{id}` | Admin | body: `display_name` only (D1) — no provider-specific field invented |
| DELETE | `/v1/connectors/{id}` | Admin | revokes; deletes the connector's own `connector_permissions` rows |
| POST | `/v1/connectors/{id}/permissions` | Admin | 400 `invalid_grant`; 409 `duplicate_grant` |
| DELETE | `/v1/connectors/{id}/permissions/{permission_id}` | Admin | scoped to its own `connector_id`; 404 if mismatched |

No route exists for "use" (op 3, no concrete action to execute yet, P3.3/P3.4's job), credential metadata/
access (ops 8-9, no `ConnectorCredential` exists), or ownership transfer (op 10, excluded) — exactly as
proposed, nothing more.

**Security tests:** cross-workspace isolation and IDOR (`test_cross_workspace_idor_...`,
`test_shared_workspace_connector_isolation_...`, HTTP equivalent); personal-connector isolation (data +
HTTP); role escalation attempts (Viewer/Member blocked on every Admin-gated op, `grantee_role` of
`"admin"`/`"owner"` rejected); unknown/`"privileged"` action-type rejection; credential-exposure structural
checks (connector schema field-name scan; HTTP response body scan for `token`/`secret`/`credential`);
client-supplied ownership-field override attempt (ignored by Pydantic's own default field handling,
verified, not just assumed).

**Test results:** focused — `pytest tests/test_connectors.py tests/test_connectors_api.py -q` → **55
passed**. Combined with the untouched `test_workspaces.py`/`test_workspaces_api.py` (63 passed, confirming
the D2 touch-point broke nothing). Full regression — `pytest -q` → **911 passed, 4 skipped** (baseline
before this task: 856 passed, 4 skipped — **+55 net, zero regressions, zero failures**).

**Git integrity:** branch `pre-asr-readiness` throughout; no staging, commit, push, reset, stash, clean, or
branch switch at any point. Baseline (81 status lines) compared after implementation: the 20 previously
tracked-modified files are unchanged in count; `app/db.py` and `app/main.py` remain on that list (already
there pre-task, now with additional uncommitted lines); `app/routers/workspaces.py` remains untracked
(`??`), now with its one authorized D2 edit; four new untracked files appear (`app/connectors.py`,
`app/routers/connectors.py`, `tests/test_connectors.py`, `tests/test_connectors_api.py`) under the
already-untracked `scriptliv_api/` tree — no new top-level status line was created outside what was already
untracked. `app/workspaces.py` has zero diff. No Phase 1/2 record, Cashfree/Stripe file, or Canary/Svarah
file was opened.

**Known limitations, restated plainly:** no OAuth flow, token exchange/refresh, or encrypted credential
storage exists (P3.2.4/P3.2.5, excluded); `provider` has no fixed allowlist yet (disclosed above); D3
(workspace deletion's effect on connectors) remains BLOCKED on P3.1 §17 item 7, untouched; no `GET` route
lists a connector's own permission grants (not in the approved §20.6 contract — grant existence is only
directly observable via a 409-on-duplicate probe, used in tests); ownership-transfer and member
self-removal remain excluded, unchanged.

**Acceptance recommendation:** P3.2.3, as implemented, meets the documented acceptance criteria added in
§20.10 (ownership immutability proven by test; `ConnectorPermission` grant-role restriction proven by test;
no credential field anywhere in the collection or API responses, proven structurally) and the governing
P3.2 §15 criteria 6-7. **This is a recommendation only — P3.2.3 is NOT marked owner-accepted by this
document.** Passing tests and a completed implementation are not the same thing as owner acceptance, per
the same discipline every prior P3.2.x milestone's own acceptance record required a separate, explicit
owner review to grant.

## 21. P3.2.4 preparation — Local-first encrypted credential storage (design only, not implemented)

**Status: PREPARATION ONLY (2026-12-14). Implementation is NOT authorized by this section** — same
two-step discipline every prior P3.2.x milestone went through. Builds on the accepted P3.2.1/P3.2.2/P3.2.3
(§13's three signed acceptance records) without reopening any of them; D3 (workspace deletion) remains
`BLOCKED` on P3.1 §17 item 7, untouched.

**Labels used in this section**, extending the document's own existing set: VERIFIED-REPO (read directly
from this repo's current code), VERIFIED-LIVE (a real, read-only command run on the actual confirmed pilot
machine during this task — see §21.2), GENERAL KNOWLEDGE (Apple's documented Keychain Services behavior,
not independently re-verified by a live programmatic call in this task), HYPOTHESIS (plausible, requires a
real experiment), OPEN QUESTION (genuinely unresolved, not guessed).

### 21.1 Confirmed architecture (carried forward, not re-decided)

Owner-approved, unchanged: local deployment on the owner's Mac mini; macOS Keychain Services as the KEK
store; envelope encryption with a separate DEK per `ConnectorCredential`; AES-256-GCM; encrypted DEKs and
ciphertext in MongoDB Atlas; the KEK never stored in MongoDB; no raw token/secret/decrypted-credential in
logs or API responses; losing the KEK requires reauthorization, never silent regeneration; transcript/
artifact data unaffected by credential-key loss; no hardware-backed-security claim without proof. All as
stated in P3.1 §11 and P3.2 §5 — this section elaborates implementation detail within those boundaries, it
does not change them.

### 21.2 Connector foundation inspection (VERIFIED-REPO, re-read directly for this task)

- `app/connectors.py`: `connectors` documents carry `_id`, `owner_canonical`/`owner_kind`/
  `owner_workspace_id`/`owner_user_id` (ownership, immutable after creation, P3.2.3 §20.13.1/accepted),
  `provider`, `display_name`, `connected_by_user_id`, `status` (`"needs_reauth"`/`"active"`/`"revoked"`),
  `created_at`/`revoked_at`. **`connector_id` (the document's own `_id`) is the one field `ConnectorCredential`
  must reference** — a plain one-to-one foreign key, exactly as P3.1 §10 already proposed.
- Ownership/permission enforcement: `get_connector_for_caller` derives authorization from the connector's
  OWN stored fields via `resolve_connector_owner_identity` + `require_role` (both unmodified, reused) —
  never a client-supplied `workspace_id`. `can_use_connector` additionally checks `connector_permissions`
  grants for Members. **Neither function reads or needs to know anything about credentials** — this
  boundary already exists cleanly; P3.2.4 must call THROUGH it (pass an already-authorized `connector` dict
  into any future credential function), never duplicate it.
- Where credential references attach: a new, separate collection (`connector_credentials`, §21.4) keyed by
  `connector_id` — never a field added directly onto `connectors` itself (keeps the high-sensitivity data
  physically separate from the low-sensitivity metadata already exposed via `_connector_view`, and keeps
  `connectors`' own existing shape, tests, and `_connector_view` allowlist completely untouched).
- Fields/APIs that must remain unchanged: every existing function signature in `app/connectors.py` and
  every route in `app/routers/connectors.py` (§20.15's own table) — P3.2.4 only ADDS a new module and
  collection; it does not edit any accepted P3.2.3 function.
- Accidental credential storage check (VERIFIED-REPO, grepped `app/*.py`/`app/routers/*.py` for
  `access_token`/`refresh_token`/`client_secret`/`oauth_token`): the only match is `app/config.py`'s own
  existing, pre-Phase-3, environment-variable-based platform secrets (`STRIPE_SECRET_KEY`,
  `CASHFREE_SECRET_KEY`, `GMAIL_CLIENT_SECRET`/`GMAIL_REFRESH_TOKEN`, `RESEND_API_KEY`, `GEMINI_API_KEY`) —
  every one of them a single, static, platform-level value read from the environment, none per-user,
  none per-connector, none stored in MongoDB, none Keychain-backed. **This confirms there is zero existing
  precedent in this codebase for encrypted-at-rest, per-connector credential storage** — P3.2.4 is
  genuinely new capability, not an extension of an existing pattern. No code anywhere accidentally stores a
  per-connector credential or a raw provider response today.

### 21.3 macOS Keychain feasibility

**VERIFIED-LIVE, this exact confirmed pilot machine, read-only commands only, no item created or
modified:**

- `/usr/bin/security` exists and exposes the standard generic-password subcommands
  (`add-generic-password`/`find-generic-password`/`delete-generic-password`/`set-generic-password-
  partition-list`) and the key-class subcommands (`create-keypair`/`find-key`/`set-key-partition-list`) —
  both families are genuinely available on this machine, not assumed.
- One login keychain: `/Users/snypartech/Library/Keychains/login.keychain-db` — the default search/unlock
  target for an interactive session, consistent with how `start_all.sh` already runs today (interactively).
- A read-only search for a nonexistent item (`security find-generic-password -s
  "com.snypar.scriptliv.connector-kek" -a "scriptliv-api"`) returned: `SecKeychainSearchCopyNext: The
  specified item could not be found in the keychain.`, process exit code **44** (`errSecItemNotFound`) —
  this is the exact, confirmed error signature a "KEK missing" code path must detect (§21.5/§21.6 test 8).
- No LaunchAgent or LaunchDaemon exists for ScriptLiv on this machine (`~/Library/LaunchAgents` lists only
  unrelated third-party entries; `start_all.sh` has no `launchctl`/`LaunchAgent`/`LaunchDaemon` reference).
  **The "unattended background service" scenario this task asks about is not just undecided in this
  document — it is literally unconfigured on this machine today.** The API currently only ever runs inside
  an interactive, logged-in session.
- No crypto/keyring Python package is installed in the API's own virtualenv (`cryptography`, `keyring`,
  `pynacl` all `ModuleNotFoundError`) — confirms zero implementation exists, consistent with this document's
  own repeated claim.

**GENERAL KNOWLEDGE (Apple's documented Keychain Services behavior — not independently re-verified by a
live programmatic `SecItemAdd`/`SecItemCopyMatching` call in this task; only the `security` CLI's read-only
subcommands were actually run):**

- **Generic password vs. cryptographic key storage:** `kSecClassGenericPassword` stores an arbitrary opaque
  secret blob, retrievable as raw bytes for use with a separate crypto library; `kSecClassKey` manages a
  `SecKey` object whose cryptographic operations happen INSIDE the Security framework itself, not accessible
  as raw bytes to an external library. **Recommendation: generic-password, holding a raw, randomly-generated
  256-bit KEK, with AES-256-GCM performed in Python memory via a separate library (e.g. `cryptography`'s
  `AESGCM`)** — this directly matches the already-approved "AES-256-GCM" requirement without needing a
  native Swift/ObjC bridge from this Python backend, which `SecKey`-class storage would effectively require.
  **Status: HYPOTHESIS, requires owner/implementer confirmation at build time** — not decided here.
- **Access-control class:** `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly` is the one `kSecAttrAccessible`
  value that plausibly supports access after a reboot without an active, currently-unlocked interactive
  session (vs. `...WhenUnlockedThisDeviceOnly`, which requires the session to be unlocked AT THE MOMENT of
  access) — and `ThisDeviceOnly` excludes iCloud Keychain sync, which a local-only KEK must never have.
  **This is the single most load-bearing unverified claim in the whole design.** Whether a background
  process can actually read an `AfterFirstUnlock`-class item depends on which keychain holds it and which
  kind of launchd job reads it (see below) — GENERAL KNOWLEDGE only, not proven on this machine.
- **LaunchAgent (per-user session) vs. LaunchDaemon (root, pre-login):** a LaunchDaemon runs as root before
  any user logs in and has no access to that user's own login keychain at all without a separate,
  system-level keychain and its own distinct setup — **likely not viable for this design without extra
  work GENERAL KNOWLEDGE suggests but does not confirm**. A LaunchAgent runs inside a specific user's login
  session and, once that user has logged in and unlocked their session at least once since boot, can
  plausibly reach an `AfterFirstUnlock`-class item in that same login keychain — this matches
  `start_all.sh`'s own existing interactive-session operating model far more naturally.
  **Recommendation: LaunchAgent, not LaunchDaemon — HYPOTHESIS, not verified.**
- **First-access authorization prompt:** the FIRST access to a keychain item from a new, previously
  unrecognized binary/codesign identity typically triggers an interactive "Allow/Deny" GUI prompt — plainly
  incompatible with a truly unattended service. `security add-generic-password -T <path>` (or an explicit
  partition-list/ACL entry at item-creation time) is the documented way to pre-authorize a specific binary.
  **Open risk, not resolved:** if the "binary" accessing the item is a bare Python interpreter
  (`.venv/bin/python3`) rather than a dedicated signed executable, path-based pre-authorization may be
  fragile across venv rebuilds or Python upgrades — GENERAL KNOWLEDGE flags this as a real risk; it is not
  resolvable from documentation alone.

**What explicitly requires a local experiment, NOT performed in this task (prohibited: no Keychain writes):**
1. Actually creating a generic-password item with a real ACL/partition-list and confirming `.venv/bin/
   python3` (or a wrapper) can read it back with no GUI prompt.
2. Actually creating, loading, and testing a LaunchAgent across a real reboot with no one logged in
   interactively (vs. merely "logged in but not at a Terminal," a meaningfully different state this task's
   own instruction explicitly warns against conflating).
3. Confirming `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`'s actual behavior on this specific macOS
   build (26.7.1/25G241) — Apple's own documentation is GENERAL KNOWLEDGE and point-release nuances are not
   independently reverified here.
4. Confirming whether shelling out to `/usr/bin/security` (a distinct system binary from this app's own
   process, from the ACL's point of view) sidesteps an app-specific ACL requirement entirely, versus calling
   the native Security.framework C API directly from this app's own process (which would need its own,
   separate ACL grant) — a real, practical tradeoff, unresolved without testing both.

### 21.4 Proposed `ConnectorCredential` data model

No collection is created by this section. Proposed shape only:

| Field | Type | Notes |
|---|---|---|
| `_id` | ObjectId | |
| `connector_id` | ObjectId | one-to-one with `connectors._id` — the ONLY ownership reference; never a second ownership scheme |
| `credential_type` | string | e.g. `"oauth2_access_token"`/`"oauth2_refresh_token"`/`"api_key"` — **no fixed enum yet**, mirroring `provider`'s own disclosed non-enum choice in P3.2.3 (§20.15): no real provider integration exists to derive a fixed list from |
| `ciphertext` | bytes | DEK-encrypted credential value (ciphertext+authentication-tag combined, per the chosen library's own convention — confirmed at build time, §21.5) |
| `nonce` | bytes | the per-encryption random nonce used for `ciphertext` — never reused under the same DEK |
| `encrypted_dek` | bytes | KEK-wrapped DEK (ciphertext+tag combined) |
| `dek_nonce` | bytes | the nonce used to wrap the DEK |
| `algorithm` | string | e.g. `"AES-256-GCM-v1"` — identifies exactly how to decrypt, versioned for future migration |
| `kek_reference` | string | which KEK/mechanism wrapped this DEK (Keychain service+account identifier, plus a KEK version number) — needed for rotation (§21.5) and the already-flagged future local→cloud KEK migration (P3.1 §11/P3.2 §10, unchanged) |
| `status` | `"active"` \| `"needs_reauth"` \| `"revoked"` | mirrors `connectors.status`'s own vocabulary, not a new one |
| `created_at` / `updated_at` | float | |
| `rotated_at` | float \| null | last time this row's DEK was re-wrapped under a new KEK — never when the credential ciphertext itself last changed |

**No ownership field is duplicated here, and no second authorization system is created.** Access to a
`ConnectorCredential` is always mediated through its `connector_id` → the EXISTING, unmodified
`get_connector_for_caller`/`can_use_connector` — exactly the same reuse discipline P3.2.3 already applied
to `connector_permissions`. **Credential access is internal-only, by design, structurally**: no route in
`app/routers/connectors.py` is modified by this section, and `_connector_view`'s existing allowlist
(§20.15) already drops any field it doesn't explicitly list — if a future bug ever joined a
`ConnectorCredential` field into a connector lookup by mistake, that same allowlist would still prevent it
from leaking, the identical structural protection already built and tested in P3.2.3.

### 21.5 Envelope-encryption lifecycle

1. **KEK create-or-retrieve:** search Keychain for the service/account identifier; if absent, generate 32
   cryptographically random bytes (`secrets.token_bytes(32)`) and store; if present, retrieve. **Race
   safety, reusing an already-accepted PATTERN, not code:** `app/workspaces.py::_ensure_owner_membership`
   (P3.2.1, accepted) already handles exactly this shape of race — attempt create, and on a
   duplicate-item signal, re-read and treat an existing, readable item as success, never a second KEK
   silently created. The SAME pattern applies here directly.
2. **DEK generation:** `secrets.token_bytes(32)` per `ConnectorCredential`, generated fresh at connect-time,
   never reused across credentials.
3. **Encrypt credential with DEK:** AES-256-GCM, a fresh random 12-byte nonce per encryption (GCM nonces
   must never repeat under the same key — a random 96-bit nonce per operation has negligible collision risk
   at this system's realistic volume). **AAD (additional authenticated data): bind the ciphertext to its own
   `connector_id`** (and `credential_type`) — so a ciphertext blob copied into a DIFFERENT credential's
   document (by a bug or a malicious direct write) fails decryption outright, rather than silently
   decrypting in the wrong context. A concrete, cheap defense, not decorative.
4. **Wrap the DEK with the KEK:** same AES-256-GCM construction, its own nonce, AAD = the credential's own
   `_id` — binding the wrapped DEK to its own document too.
5. **Store in MongoDB:** `ciphertext`/`nonce`/`encrypted_dek`/`dek_nonce`/`algorithm`/`kek_reference` as
   proposed in §21.4. The KEK itself NEVER leaves Keychain, NEVER appears in this document, per the
   already-approved non-negotiable rule.
6. **Retrieve + unwrap:** read the KEK from Keychain, read the encrypted DEK + its nonce from MongoDB,
   decrypt the DEK, then decrypt the credential ciphertext using the DEK and its own nonce.
7. **Decrypt only in memory:** a single, narrow internal function (e.g. `decrypt_credential_for_internal_
   use(...)`) is the only place a plaintext credential value ever exists — never written back to MongoDB,
   never logged, never returned through any function `app/routers/connectors.py` or any other router calls.
8. **Leak prevention:** no encryption/decryption function logs its own arguments; an `InvalidTag` (GENERAL
   KNOWLEDGE: the real exception `cryptography`'s AESGCM implementation raises on tag-mismatch — not
   independently re-verified live in this task, since no crypto library is installed yet, §21.3) must be
   caught and converted to an application-level exception that never embeds ciphertext or key bytes in its
   own message.

**Versioning:** `algorithm` + `kek_reference` (already flagged as a planned field in P3.2 §10, reused here
unchanged, not reinvented). **Rotation/re-wrapping:** generate a new KEK, decrypt every existing
`encrypted_dek` with the OLD KEK, re-encrypt (wrap) that SAME DEK under the NEW KEK, update only
`encrypted_dek`/`dek_nonce`/`kek_reference`/`rotated_at` — the credential `ciphertext`/`nonce` are never
touched, the entire point of envelope encryption (restated mechanically from the already-approved design,
not re-decided).

**Safe failure on tag mismatch:** caught, mapped to a dedicated application exception (e.g.
`CredentialIntegrityError`), treated identically to a missing-KEK outcome by the Credential Manager: mark
the connector `needs_reauth`, never retried blindly, never logged with ciphertext/key material.

**Backup/recovery:** unchanged from the already-approved design (P3.2 §5) — the KEK must be backed up
*separately* from the MongoDB-side encrypted data. **Extended explicitly here for the backup-restoration
case this task specifically asks about:** restoring a MongoDB backup to a DIFFERENT machine restores
ciphertext with NO matching KEK on that new machine (Keychain items never travel with a database backup, by
design) — every credential becomes immediately "KEK missing" (§21.6) on first use there. **Open, not
decided:** whether a restored instance should proactively surface a startup-time warning ("N connector
credentials need reauthorization") rather than let an operator discover this request-by-request — a UX/ops
recommendation, flagged, not resolved.

**Not invented here, left for build time (HYPOTHESIS, requires owner/implementer confirmation, not decided
by this document):** the exact byte-layout — whether ciphertext and authentication tag are stored as one
combined field or two separate fields — depends entirely on which specific crypto library is chosen; this
document does not fix a library or a byte layout in advance.

### 21.6 Failure and recovery analysis

| Scenario | Expected behavior | Connector usable? | Reauth required? | Existing data recoverable? | Safe to log |
|---|---|---|---|---|---|
| KEK missing | DEK unwrap fails with a "not found" signature (VERIFIED-LIVE error shape, §21.3), not a tag mismatch | No | Yes | No — explicit, approved outcome | `connector_id`, "kek_not_found" — never key material (none exists to leak) |
| KEK inaccessible (ACL denies this process) | Retrieval fails with a permission-denied signature, distinct from "not found" | No | Yes (app-level outcome identical to missing; root cause differs for operator diagnosis — this one is fixable without data loss) | Not from this process; yes once ACL is fixed | `connector_id`, "kek_access_denied" |
| Keychain locked | Retrieval fails with a locked-specific signature; often transient | No | Yes, unless unlocking resolves it — **OPEN QUESTION: retry on next access vs. require explicit manual reauth even after unlock, not decided** | Yes, once unlocked (unlike "missing") | `connector_id`, "keychain_locked" |
| Keychain access denied | Same as "inaccessible" above | No | Yes | Depends on cause | `connector_id`, "kek_access_denied" |
| Encrypted DEK missing (document corruption, not a Keychain problem) | Decrypt path fails at the DEK-read step, a data-integrity issue distinct from KEK availability | No | Yes | No | `connector_id`, "dek_missing" — logged as a distinct event from a KEK-availability issue |
| Credential ciphertext corrupted | `InvalidTag` on decrypt | No | Yes | No | `connector_id`, "credential_integrity_failed" |
| Authentication-tag verification failure | Same as "ciphertext corrupted" — the tag check IS the corruption detector | No | Yes | No | same as above |
| Process restart | KEK retrieved fresh, not from an in-process-only cache that wouldn't survive a restart | Yes, unaffected | No | Yes | n/a |
| Machine reboot | **Depends entirely on the unresolved unattended-access question (§21.3)** — must fail safely (needs_reauth), never hang on a prompt nobody can answer, never crash the whole service | Unverified | Possibly | Yes, if access succeeds; otherwise same as "missing" | `connector_id`, "reboot_access_unverified" if it occurs |
| User login session unavailable | Relevant specifically to a LaunchDaemon-before-login scenario — **OPEN, depends on the unresolved ACL/accessibility-class question** | Unverified | Possibly | Unverified | `connector_id` |
| Keychain item deleted (e.g. via Keychain Access.app) | Identical to "KEK missing" from the app's own point of view | No | Yes | No | same as "kek_not_found" |
| KEK rotation | Every `encrypted_dek` re-wrapped under the new KEK; `ciphertext`/`nonce` never touched (§21.5) | Yes, throughout | No | Yes | `kek_version` old/new, never key bytes |
| Backup restoration to a different machine | Ciphertext restores; no matching KEK exists on the new machine | No, on first use | Yes, for every restored credential | No, on the new machine (by design — the KEK never travels with the backup) | aggregate count, not per-credential detail, at startup (recommended, not decided) |
| Connector revocation | `connectors.status` → `"revoked"` (P3.2.3, unmodified) — this milestone's own addition: the `ConnectorCredential` row must ALSO be deleted immediately and irreversibly (P3.1 §11's already-approved rule, restated) | No | N/A — intentionally revoked | No — deliberate, approved, immediate deletion | `connector_id`, "credential_revoked" |
| Connector deletion (a future, not-yet-authorized milestone) | No "delete a connector" operation exists today (only revoke) — **correctly out of scope; not addressed, since the operation itself doesn't exist** | N/A | N/A | N/A | N/A |

**Never silently generate a new KEK and pretend existing credentials remain decryptable** — restated as a
hard constraint on every row above where the KEK is unavailable: the only outcomes are "retry/fix access"
or "mark needs_reauth," never "create a replacement KEK and move on."

**Transcripts/artifacts unaffected, confirmed (VERIFIED-REPO):** neither `app/connectors.py` nor any
function proposed above references `sessions`/`artifacts`/`qa_turns`/`feedback` — zero collection overlap,
structurally, the same isolation already proven for the rest of the connector foundation.

### 21.7 Mandatory nine-test readiness matrix

| # | Setup | Action | Expected result | Security invariant | Deterministic (CI-safe)? | Requires a real Keychain experiment? |
|---|---|---|---|---|---|---|
| 1. Initial KEK creation exactly once | No existing item (mocked interface) | Call create-or-retrieve twice (or from two concurrent callers) | Exactly one logical KEK; the second caller reads back the SAME bytes via the duplicate-item race path (§21.5 step 1) | No silently orphaned second KEK | Partially — the RACE-HANDLING LOGIC is testable against a mocked interface now; the REAL Keychain's own concurrency behavior is not | **Yes**, for final real-machine confirmation |
| 2. Existing KEK retrieval | A KEK already exists (mocked) | Retrieve twice | Same bytes both times, no new item created | No accidental duplicate creation on a plain read | Yes, fully, via mock | No (a real-machine read-only confirmation is low-risk but not required to trust the logic) |
| 3. Round trip | A fixed in-memory test KEK (not a real Keychain item) | Encrypt a test value with a fresh DEK, wrap DEK, store, retrieve, unwrap, decrypt | Decrypted value == original, byte-for-byte | Ciphertext never equals plaintext; nonce never reused in-test | **Yes, fully** — pure crypto logic, Keychain irrelevant to this test | No |
| 4. Tampering / tag rejection | A valid ciphertext from test 3 | Flip one bit in ciphertext, tag, or nonce; decrypt | `InvalidTag`-equivalent raised; never returns wrong/partial plaintext | No silent corruption acceptance | **Yes, fully** | No |
| 5. Process restart preserves decryptability | Encrypt something; construct a FRESH retrieval-function instance (simulating a new process, no in-memory cache carried over) | Decrypt using the freshly-retrieved KEK | Succeeds identically to before "restart" | No hidden in-process-only caching | Yes, for the application logic, via mock | Partially — a real kill-and-restart against the REAL Keychain is the non-deterministic complement |
| 6. Reboot + unattended service startup | A real LaunchAgent/LaunchDaemon, a real reboot, no interactive login | Attempt KEK retrieval | Either succeeds with no GUI prompt, or fails into the documented needs_reauth path — never hangs, never crashes | No insecure fallback, no indefinite hang | **No** — cannot be meaningfully mocked; the entire point is a real machine/OS/session-state interaction | **Yes — the single highest-risk, least-verifiable item in this whole plan** |
| 7. Locked/unavailable Keychain fails safely | Mocked retrieval raises the "locked"/"access denied" error shape | Attempt any credential operation | Clear, caught exception; connector marked needs_reauth; never an insecure fallback, never an uncaught crash | Fail closed, not open | Yes, for the application-handling logic, via mock | Partially — confirming the REAL error code when the login keychain is actually locked requires a real-machine check not performed in this task (would itself alter machine state, e.g. `security lock-keychain`, avoided per this task's own restrictions) |
| 8. Missing KEK → safe reauth path | Mocked retrieval returns "not found" (VERIFIED-LIVE signature, §21.3: exit 44) | Attempt to decrypt a credential whose KEK is now gone | Connector marked needs_reauth; no new KEK silently generated; no pretense of continued decryptability | The core non-negotiable rule, directly tested | **Yes, fully** — the real error signature was already confirmed live; the application logic around it is pure, mockable code | No |
| 9. KEK rotation / re-wrap without re-encrypting payloads | An existing DEK wrapped under KEK-v1, with its own stored ciphertext | Rotate to KEK-v2: unwrap under v1, re-wrap under v2 | `ciphertext`/`nonce` byte-identical before and after; decryption under the NEW KEK succeeds and yields the original plaintext | Payload never touched during rotation — proof, not assertion | **Yes, fully** — pure application-level crypto logic, two in-memory test keys, no real Keychain needed | No |

**Net:** tests 3, 4, 8, 9 are fully deterministic today, buildable and provable in CI with zero machine
dependency. Tests 2, 5, 7 are deterministic for the application logic via a mocked Keychain interface, with
a real-machine confirmation as a lower-risk complement. **Test 1 and, critically, test 6 require an actual
local macOS experiment this preparation task did not and could not perform** (prohibited: no Keychain
writes) — test 6 in particular is the one genuine go/no-go gate for the entire unattended-pilot story.

### 21.8 Security requirements and how tests will prove them

- **Workspace/connector ownership boundaries:** every future credential function takes an
  ALREADY-authorized `connector` dict (the output of the existing, unmodified `get_connector_for_caller`)
  as its only input — never a bare id, never a bare `workspace_id`. Proof: a test asserting the function's
  own signature makes it structurally impossible to call without having already passed the P3.2.3
  authorization gate (the same discipline `can_use_connector` already follows for its own `connector`
  parameter).
- **Existing role/permission checks preserved:** no change to `require_role`, `can_use_connector`,
  `get_connector_for_caller`, or any P3.2.1-3 function. Proof: the full existing `test_connectors.py`/
  `test_connectors_api.py`/`test_workspaces.py`/`test_workspaces_api.py` suites re-run unchanged, zero
  regressions, alongside new P3.2.4-specific tests.
- **No credential access through client-supplied ownership fields:** unchanged from P3.2.3's own existing
  mechanism (ownership always server-derived) — no new client-facing field is introduced for this at all.
- **No secret exposure in logs/exceptions:** a `caplog`-based test asserting no known test-plaintext value
  or key-material string appears in logs after a deliberately-triggered decrypt failure — the SAME
  technique `test_cleanup_failure_after_successful_removal_does_not_restore_membership_and_is_logged`
  (P3.2.3) already uses, applied to a new subject.
- **No secret exposure in API responses:** `_connector_view`'s existing allowlist (§20.15) already
  structurally prevents this; a test extends `test_no_credential_material_in_connector_responses` (P3.2.3)
  to assert the same property even if a `ConnectorCredential`-shaped dict were hypothetically merged in.
- **No plaintext persistence:** a test inspecting the raw stored `connector_credentials` document directly,
  asserting the original plaintext substring never appears anywhere in its serialized form.
- **No credential access by unauthorized Members/Viewers:** a test calling the future internal decrypt
  function with a Member/Viewer-resolved identity, asserting denial — mirroring `can_use_connector`'s own
  existing role-gating tests.
- **No accidental credential deletion on member removal:** D2's existing cleanup
  (`invalidate_connector_grants_for_member`, P3.2.3, accepted, unmodified) only ever touches
  `connector_permissions` — a test asserts a credential row's own document (same `_id`, same ciphertext) is
  untouched after a membership removal, extending `test_removal_cleanup_preserves_connector_ownership_and_
  records` (P3.2.3) one collection further.
- **No impact on transcripts/artifacts:** structural, by the zero-collection-overlap property already
  confirmed in §21.2/§21.6 — no test can accidentally exercise a code path that doesn't exist.

### 21.9 Dependencies and unresolved owner decisions

**Dependencies:** P3.2.1/P3.2.2/P3.2.3, all accepted, reused unmodified (§13). No dependency on P3.2.5/
P3.2.6 for the encryption module itself.

**Unresolved, not silently decided:**
1. Generic-password vs. `SecKey`-class Keychain item for the KEK — recommend generic-password (§21.3).
2. `kSecAttrAccessible` class — recommend `AfterFirstUnlockThisDeviceOnly` (§21.3) — **requires a real
   experiment to confirm, not just a recommendation to accept.**
3. LaunchAgent vs. LaunchDaemon for any future unattended operation — recommend LaunchAgent (§21.3) — no
   such job exists on this machine today; this is a from-scratch decision, not a change to an existing one.
4. The ACL/pre-authorization mechanism for an unattended process — genuinely unresolved, requires testing
   both a `security` CLI-based approach and a native Security.framework call (§21.3).
5. Locked-Keychain retry policy: retry automatically on next access vs. require explicit manual
   reauthorization even after unlock (§21.6) — OPEN.
6. Backup-restored-instance UX: proactive startup-time warning vs. discover request-by-request (§21.5/§21.6)
   — OPEN.
7. `credential_type` taxonomy — no fixed enum yet, same disclosed non-enum choice already accepted for
   `provider` in P3.2.3 (§20.15).
8. Exact ciphertext/tag byte-layout (combined vs. separate fields) — depends on the specific crypto library
   chosen at build time, not fixed here (§21.5).
9. D3 (workspace deletion) — still `BLOCKED` on P3.1 §17 item 7, unchanged; now also relevant to credential
   deletion (a deleted workspace's connectors' credentials would need the same still-undecided lifecycle
   this document has never resolved) — carried forward, not reopened, not resolved here.

### 21.10 Implementation readiness classification

**Not a simple "ready" / "blocked" call — this milestone genuinely splits in two.**

The data model (§21.4), the envelope-encryption lifecycle's pure cryptographic logic (§21.5), and six of
the nine required tests (§21.7: 2, 3, 4, 5's application-logic half, 7's application-logic half, 8, 9) are
**fully ready to implement and prove deterministically today** — zero machine dependency, zero owner
decision blocking them beyond confirming the HYPOTHESIS items in §21.9 (1, 7, 8), which are ordinary
build-time implementation details, not open policy questions.

The unattended-service story (§21.9 items 2-6, and test 6 specifically) is **not ready to be considered
complete** — not because of an unmade policy decision alone, but because the one question that actually
matters (does a background process reach an `AfterFirstUnlock` Keychain item without a login session and
without a GUI prompt, on this exact machine) cannot be answered by documentation, recommendation, or owner
approval. It requires a real, local experiment this preparation task was explicitly prohibited from
performing (no Keychain writes).

**Recommended classification: implementation of P3.2.4 may be authorized to START (the deterministic 80% —
data model, crypto lifecycle, mocked-interface tests 1-5/7-9's logic halves), but P3.2.4 cannot be
considered COMPLETE or ready for owner acceptance until the real-machine experiments for tests 1 and 6 (and
the real-machine halves of 5/7) are actually run on this confirmed pilot machine and their results
reported** — these are late-stage acceptance gates belonging INSIDE the milestone's own build-and-test
cycle, not pre-implementation blockers and not something this preparation document can satisfy by writing
more text.

**Separate implementation authorization requirement, unchanged discipline:** this section, like every
P3.2.x preparation before it, does not authorize implementation. A separate, explicit "authorize P3.2.4
implementation" request is required before any application code, test, or dependency is added — and even
once given, that authorization covers building toward the above, not a claim that P3.2.4 is finished until
the real-Keychain experiments (test 1, test 6, and the real-machine halves of 5/7) are actually performed
and their results are part of the milestone's own completion report.

## 22. P3.2.4 final architecture decisions (2026-12-14)

**Status: PROPOSED — AWAITING OWNER APPROVAL for every decision below, unless otherwise marked.**
Resolves §21's nine open items with technically justified recommendations. **Nothing here is implemented;
nothing here is owner-approved by virtue of being written down.** Labeled `P3.2.4-D1` through `P3.2.4-D9`
to avoid collision with P3.2.3's own `D1-D5` (§20.13) — different milestone, different decision set, same
numbering discipline. Confirmed architecture (local Mac mini, Keychain KEK, envelope encryption, DEK per
credential, AES-256-GCM, encrypted material in Atlas, KEK never in Mongo, no plaintext anywhere, no silent
KEK regeneration, transcripts/artifacts unaffected, no hardware-backed claim without proof) is carried
forward from P3.1 §11 / P3.2 §5 / §21.1, unchanged, not reopened.

**New VERIFIED-LIVE evidence gathered for this round (this exact confirmed pilot machine, read-only, no
Keychain/system state touched):** `/System/Library/Frameworks/Security.framework` exists at the standard
system path. The API's own venv interpreter resolves to
`/opt/homebrew/Cellar/python@3.15/3.15.2/Frameworks/Python.framework/Versions/3.15/bin/python3.15` and is
**ad-hoc signed** (`codesign -dv`: `flags=0x2(adhoc)`, `TeamIdentifier=not set`, `Signature=adhoc`) — this
is concrete, machine-verified evidence (not speculation) that this binary's code-signing identity is
locally generated and tied to its exact file hash, directly informing P3.2.4-D4 below.

### P3.2.4-D1 — Keychain item type

**Recommendation: `kSecClassGenericPassword` (generic-password item) holding a raw, randomly-generated
256-bit KEK, with AES-256-GCM performed in Python memory via a separate library (e.g. `cryptography`'s
`AESGCM`) — not a `SecKey`-class item.**

1. **Choice:** generic-password.
2. **Why it fits:** ScriptLiv's backend is Python, not Swift/Objective-C. `SecKey`-class storage keeps the
   actual cryptographic operation INSIDE the Security framework, reachable cleanly only from native
   code — using it from Python would require a native bridge (PyObjC or a ctypes binding to
   Security.framework's C API) just to perform an operation this system can do with a well-understood,
   already-audited Python library once it has the raw key bytes. Generic-password gives this app exactly
   that: an opaque secret blob, retrievable as bytes, with the actual AES-GCM math done in a library this
   backend already controls and can test deterministically (§21.7 tests 3/4/8/9).
3. **Alternatives/trade-offs:** `SecKey` would keep the KEK's raw bytes from ever existing in this
   process's own memory at all (the framework does the unwrap internally) — a genuinely stronger isolation
   property IF reachable cleanly from Python. Rejected for now because that reachability is itself
   unproven (would need PyObjC/ctypes, neither installed, neither tested) and because it would entangle
   the DEK-wrap operation with native Security.framework key-usage policies this document has not
   investigated. Revisit only if PyObjC-based `SecKey` access is separately validated as reliable.
4. **Security/operational implications:** a generic-password item's raw bytes, once read, live in Python
   process memory for the duration of each operation — the same exposure window every other secret this
   backend already handles (JWT secret, Stripe/Cashfree/Gmail keys, all plain env vars in memory today) —
   not a new risk category, just applied to a Keychain-sourced value instead of an env var.
5. **How tested:** §21.7 test 2 (retrieval) and test 3 (round trip) — both fully deterministic via a mocked
   interface returning fixed bytes; no real Keychain item needed to prove the application logic.
6. **Owner approval: OWNER APPROVED (2026-12-14).**

### P3.2.4-D2 — Keychain accessibility class

**Recommendation: `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`, with the explicit caveat that this
recommendation is NOT validated and must not be treated as confirmed until P3.2.4-D9's real-machine
experiments actually run.**

1. **Choice:** `AfterFirstUnlockThisDeviceOnly`.
2. **Why it fits:** of the realistic `kSecAttrAccessible` values, this is the only one that plausibly
   survives a reboot without requiring an actively-unlocked interactive session at the moment of access —
   `WhenUnlockedThisDeviceOnly` requires the session to be unlocked AT ACCESS TIME, which a background
   process starting before anyone logs in cannot satisfy. The `ThisDeviceOnly` suffix is non-negotiable
   regardless of which base class is chosen — it excludes iCloud Keychain sync, and a local-only KEK must
   never leave this machine (§21.1, unchanged).
3. **Alternatives/trade-offs:** `WhenUnlockedThisDeviceOnly` is strictly more restrictive and would be
   preferable security-wise IF this service only ever runs in an actively-unlocked foreground session
   (matching today's actual operating model, §21.3's own finding: no LaunchAgent exists yet, the API only
   runs interactively) — **this is the live tension in this decision**: the MORE permissive class
   (`AfterFirstUnlock`) is being recommended to support a FUTURE unattended mode that doesn't exist on this
   machine today. **Do not assume `AfterFirstUnlock` is accessible in every unattended configuration** —
   per this task's own explicit instruction — its behavior for a LaunchDaemon (root, pre-login) is
   materially different from a LaunchAgent (user session, post-first-unlock), covered in P3.2.4-D3.
4. **Security/operational implications:** choosing the more permissive class now, before an unattended
   mode exists, means the KEK is retrievable slightly more broadly than strictly necessary for TODAY's
   interactive-only operation — an accepted, disclosed trade-off in exchange for not having to redesign
   this when the unattended mode is eventually built. If the unattended mode is never built, the stricter
   `WhenUnlockedThisDeviceOnly` would have been the better choice in hindsight — this is a real, open
   trade-off, not resolved by this document, flagged for owner judgment.
5. **How tested:** application-logic retrieval tests (§21.7 tests 2/5) don't depend on which accessibility
   class is chosen — they test the retrieval FUNCTION against a mock. **Only a real experiment on this
   machine (§21.7 test 6, §22's P3.2.4-D9 below) can confirm the class's actual real-world behavior.**
6. **Owner approval required:** yes — **PROPOSED — AWAITING OWNER APPROVAL**, and explicitly flagged as
   unconfirmed pending real-machine testing even after approval.

### P3.2.4-D3 — Background service deployment model

**Recommendation: keep the existing foreground/interactive process model for now; if and when an
unattended mode is built, use a per-user LaunchAgent, not a LaunchDaemon. Do not create or install either
in this task (not performed, per scope).**

1. **Choice:** foreground/interactive today; LaunchAgent (not LaunchDaemon) if/when unattended operation is
   authorized as its own future milestone.
2. **Why it fits:** `start_all.sh` (VERIFIED-REPO, §21.3) already runs this entire stack — API, relay,
   Canary worker, Next.js, Caddy, ngrok — interactively, in a logged-in session, today. This already
   satisfies `WhenUnlocked`-class Keychain access trivially (the session IS unlocked, because a human is
   running it). **No LaunchAgent or LaunchDaemon exists for ScriptLiv on this machine** (re-confirmed,
   §21.3) — introducing one is a new capability, not a change to an existing one, and this task does not
   authorize building it. A LaunchAgent, when eventually built, runs inside a specific user's own login
   session and can plausibly reach that user's own login keychain once unlocked at least once since boot —
   matching the existing session model far more naturally than a LaunchDaemon.
3. **Alternatives/trade-offs:** a LaunchDaemon runs as root, before any login, and would need either a
   separate SYSTEM keychain (not the user's login keychain at all) or a more complex cross-session Keychain
   access setup — GENERAL KNOWLEDGE suggests this is real extra complexity with no corresponding benefit for
   a single-user pilot machine; rejected unless a future, separately-justified requirement (e.g. running
   with no user ever logged in at all) makes it necessary.
4. **Security/operational implications:** staying foreground/interactive for now means the entire
   unattended-access risk (P3.2.4-D2's open tension) is DEFERRED, not resolved — this is explicitly a
   recommendation to NOT build the riskiest part of this design until it's actually needed, consistent with
   YAGNI. Process supervision/recovery for a future LaunchAgent (restart-on-crash, `KeepAlive`) is GENERAL
   KNOWLEDGE (`launchd`'s own documented behavior) and not evaluated further here, since nothing is being
   built.
5. **How tested:** N/A for the "stay interactive" half (nothing to test, no change). The LaunchAgent half
   is exactly §21.7 test 6 — the one test this preparation cannot perform.
6. **Owner approval: OWNER APPROVED (2026-12-14).** No service is created by this approval — building a
   LaunchAgent remains a separate, future, not-yet-authorized milestone.
   No service is created by this decision regardless of approval; building one is a separate, future,
   not-yet-authorized milestone.

### P3.2.4-D4 — Keychain access-control mechanism

**Recommendation: prefer the `security` CLI (via a narrow internal subprocess wrapper) over a native
Security.framework binding from this app's own Python process, specifically because of the ad-hoc-signing
evidence gathered this round — but do not treat this as validated without a real ACL experiment.**

1. **Choice:** `security` CLI subprocess wrapper, pre-authorized via `security add-generic-password -T
   /usr/bin/security` (or an explicit partition-list entry) at KEK-creation time.
2. **Why it fits:** **new VERIFIED-LIVE finding this round:** this backend's own Python interpreter
   (`.../python3.15`) is **ad-hoc signed** — its code signature is generated locally from its own file hash,
   not a stable Developer ID identity, and `TeamIdentifier=not set`. Any Keychain ACL keyed to THIS exact
   binary's signing identity would plausibly break on the next `brew upgrade python@3.15` (a new binary,
   a new hash, a new ad-hoc signature) — a real, concrete fragility, not a theoretical one. `/usr/bin/
   security`, by contrast, is Apple's own stable, system-shipped binary (GENERAL KNOWLEDGE: Apple-signed,
   present at a fixed path on every macOS install, not something a `brew upgrade` ever touches) — a far
   more stable ACL target. Shelling out to it trades structured native API access for a stable, simple
   trust anchor.
3. **Alternatives/trade-offs:** a native binding (PyObjC or ctypes against Security.framework) would avoid
   parsing CLI text output and avoid a subprocess call per operation — genuinely cleaner engineering IF the
   ACL-stability problem didn't exist. Rejected as the PRIMARY mechanism specifically because of the
   ad-hoc-signing evidence above; could be revisited if this backend is ever given a real, stable code
   signature (e.g. packaged and signed with a real Developer ID) rather than run from a bare Homebrew
   interpreter.
4. **Security/operational implications:** an ACL scoped to `/usr/bin/security` is coarser than one scoped
   to this app specifically — in principle, ANY process on this machine that can invoke `/usr/bin/security`
   with the right arguments (and present whatever OS-level authorization the ACL itself demands) could read
   the item, not just this app. This is a real, disclosed trade-off between stability and specificity, not
   hidden. **Anything beyond this cannot be guaranteed until the actual service is packaged and tested**
   (per this task's own explicit instruction) — dev vs. production execution, and interactive vs.
   unattended operation, may each behave differently and neither is verified here.
5. **How tested:** not testable by a mock — this is precisely an ACL/OS-trust question, requiring the real
   experiment in P3.2.4-D9 below (create a real item with a real ACL, confirm which caller can read it
   without a prompt).
6. **Owner approval required:** yes — **PROPOSED — AWAITING OWNER APPROVAL**, with an explicit note that
   this is the least-certain recommendation in this entire document — it is a reasoned bet given the
   ad-hoc-signing evidence, not a proven answer.

### P3.2.4-D5 — Locked/unavailable Keychain retry policy

**Recommendation: no automatic blind retry; a single attempt per request-triggered access, a short,
explicitly-bounded retry ONLY for a background-initiated proactive check (not request-triggered), and
`needs_reauth` only after exhausting that bound — never on the first transient failure, and never by
generating a replacement KEK.**

1. **Choice:** bounded retry for background checks, no retry for request-triggered access, explicit
   `needs_reauth` transition after the bound, distinct handling per failure type.
2. **Why it fits:** distinguishing failure types (§21.6 table, carried forward) matters for user experience
   without ever compromising the safety rule. "Locked" is often transient (resolves on the next unlock) —
   retrying a REQUEST the user is actively waiting on would add latency for no benefit (the user can just
   try again); a periodic background health-check (not built in P3.2.4, a future monitoring concern, P3.1
   §12) is a more sensible place for a bounded retry, e.g. 3 attempts with a short backoff, matching no new
   pattern — this project has no existing generic retry/backoff wrapper for external calls (P3.0's own
   audit, `phase3_readiness_audit.md` line 108, confirmed absent) so this would be the first, kept small and
   purpose-built, not a speculative general framework.
3. **Alternatives/trade-offs:** retrying blindly on every request (rejected — adds latency/complexity for a
   condition the backend can't fix mid-request anyway); never retrying at all, even in the background
   (rejected — would surface a transient lock as a permanent reauth requirement sooner than necessary,
   worse UX for no safety benefit).
4. **Security/operational implications:** **non-negotiable, restated from §21.6/P3.1 §11:** permission
   denial, missing KEK, and invalid KEK (tag-mismatch/corruption) are NEVER retried as if transient — each
   maps directly and immediately to `needs_reauth` (or a distinct "integrity failure" log event for
   corruption specifically, per §21.6), with **no code path that generates a replacement KEK when encrypted
   credentials already exist** — this exact sentence from the task's own instruction is treated as an
   absolute invariant, not a default to be tuned.
5. **How tested:** §21.7 test 7 (locked/unavailable → safe failure) and test 8 (missing KEK → safe
   reauth) — both fully deterministic via a mocked interface returning each specific error shape; the
   retry-COUNT/backoff behavior itself is equally mockable (assert the function gives up after exactly N
   attempts, never fewer, never more, never silently).
6. **Owner approval: OWNER APPROVED (2026-12-14).** Retry bound fixed at implementation time: 3 attempts,
   exponential backoff base 30s (mirroring `account_deletion.py`'s own existing `BACKOFF_BASE_SECONDS`
   constant, VERIFIED-REPO precedent, not a new number invented from nothing) — background health-check
   context only, never a request-triggered retry.

### P3.2.4-D6 — Backup and restore experience

**Recommendation: MongoDB-side data (encrypted DEKs/ciphertext) is recoverable via Atlas backup exactly
like any other collection; the KEK is NEVER part of that backup and NEVER exportable in plaintext — a
replaced machine, a lost Keychain, or a deleted KEK item each mean every affected connector requires
reauthorization, with no exception, no workaround, and no plaintext KEK export path offered at any point.**

| Scenario | Recoverable | Requires reauthorization |
|---|---|---|
| Mac mini replaced | MongoDB-side data only (via Atlas, independent of this machine) | Yes — every connector, since the new machine's Keychain has no KEK |
| Keychain lost (corruption, disk issue) | MongoDB-side data only | Yes — same as above |
| KEK deleted (manual or accidental) | MongoDB-side data only | Yes — identical to "KEK missing" (§21.6) |
| MongoDB restored from backup | The restored encrypted DEKs/ciphertext themselves | Only if the KEK that wrapped them is ALSO still present on the restoring machine — otherwise yes |
| Encrypted DEKs present, original KEK unavailable | Ciphertext bytes exist but are cryptographically inert without the KEK | Yes, unconditionally — this is the exact "KEK missing" case, not a special one |

1. **Choice:** no plaintext KEK export, ever; reauthorization is the universal recovery path when the KEK
   and the data are ever separated across machines.
2. **Why it fits:** this is a direct, mechanical restatement of the already-approved rule (P3.1 §11/§21.5)
   applied to each concrete scenario the task lists — not a new decision, a worked example of the existing
   one. Exporting a plaintext KEK "just this once" for disaster recovery would defeat the entire envelope-
   encryption design (§21.1's own non-negotiable rule) and is explicitly rejected, per the task's own
   instruction.
3. **Alternatives/trade-offs:** a KEK-backup mechanism (e.g. a separate, offline, physically-secured copy of
   the KEK bytes, restorable to a new machine's Keychain) WOULD allow full recovery without reauthorization
   — this is a real, legitimate pattern in other systems, but it introduces its own custody/handling
   problem (where does that backup copy live, who can access it, how is IT protected) that this document
   has no mandate to design and the owner has not asked for. **Not recommended for the pilot; flagged as a
   possible future enhancement, not decided here.**
4. **Security/operational implications:** the practical consequence is that a hardware failure or machine
   replacement is a full connector-reauthorization event for every connected provider — an operational cost
   disclosed plainly, not hidden, consistent with "losing the KEK requires affected connectors to be
   reauthorized" already being the approved behavior for the SINGLE-machine case; this merely confirms the
   SAME consequence extends to the multi-machine/backup case, because the mechanism (Keychain-only KEK
   storage) is identical in both.
5. **How tested:** §21.7 test 8 (missing KEK) directly represents this scenario at the application level —
   a restored/replaced-machine Keychain simply presents the same "not found" signature (§21.3, VERIFIED-LIVE)
   as any other missing-KEK case; no separate test logic is needed, confirming this is genuinely the SAME
   code path, not a special case requiring its own branch.
6. **Owner approval: OWNER APPROVED (2026-12-14).** No plaintext KEK export, ever, confirmed final; no
   future KEK-backup enhancement is pursued under this milestone.

### P3.2.4-D7 — Credential type taxonomy

**Recommendation: three types only — `oauth2_access_token`, `oauth2_refresh_token`, `api_key` — covering
exactly what P3.1's own approved connector strategy (Google Calendar/Meet, Jira, all OAuth 2.0) actually
needs, nothing speculative.**

1. **Choice:** `{"oauth2_access_token", "oauth2_refresh_token", "api_key"}`, stored as a plain string field,
   validated against this fixed, small set — not an open string (unlike `provider` in P3.2.3, which was
   deliberately left unenumerated because no provider list exists yet; credential TYPES are a much smaller,
   genuinely closed set determined by OAuth 2.0's own token model, which P3.1 already committed to for
   every approved connector).
2. **Why it fits:** every provider P3.1 actually approved investigating (Google Calendar, Google Meet,
   Jira) uses OAuth 2.0 authorization-code flow (P3.1 §11, GENERAL KNOWLEDGE, unchanged) — which produces
   exactly an access token and, where refresh is supported, a refresh token. `api_key` is included for
   completeness (some providers use static API keys instead of OAuth, though none of P3.1's approved
   providers do) — not for a hypothetical future provider, but because distinguishing "this credential
   needs periodic refresh" from "this credential is a static key with no refresh concept" is a real,
   load-bearing distinction the future Credential Manager (P3.2.5) will need to branch on.
3. **Alternatives/trade-offs:** a client-secret type (e.g. `oauth2_client_secret`) was considered and
   REJECTED — ScriptLiv's own OAuth client secret (the app's registration with each provider, e.g. a Google
   Cloud OAuth client ID/secret) is a PLATFORM-level secret, one value per provider integration, not
   per-connector — it belongs in `config.py`'s existing environment-variable pattern (exactly like
   `GMAIL_CLIENT_SECRET` already works, VERIFIED-REPO, §21.2), never in a per-connector
   `ConnectorCredential` row. Including it in this taxonomy would conflate two different secrets with two
   different lifecycles and two different owners (ScriptLiv's own app registration vs. a specific user's
   connection) — explicitly avoided.
4. **Security/operational implications:** a closed, validated set means an unexpected `credential_type`
   value is rejected at write time (mirroring `add_member`'s/`grant_permission`'s own validate-and-reject
   precedent, P3.2.2/P3.2.3) — no speculative "generic credential platform" is built, directly matching the
   task's own instruction to avoid that.
5. **How tested:** a direct unit test asserting an unrecognized `credential_type` value is rejected, the
   same shape as P3.2.3's own `test_grant_rejects_unknown_action_type`.
6. **Owner approval: OWNER APPROVED (2026-12-14).**

### P3.2.4-D8 — Ciphertext byte layout

**Recommendation: tag INCLUDED in the ciphertext representation (the standard behavior of Python's
`cryptography` library's `AESGCM.encrypt`, which appends the 16-byte tag to the ciphertext output), stored
as one `ciphertext` field plus a separate `nonce` field — not three separate fields.**

1. **Choice:** `ciphertext` (payload + 16-byte tag, combined, as the chosen library naturally produces it),
   `nonce` (12 bytes, separate, since it must be stored and supplied back at decrypt time but is not part
   of what the tag authenticates in the same sense), `encrypted_dek`/`dek_nonce` as the identical pair one
   level up for the wrapped DEK, `algorithm` (e.g. `"AES-256-GCM-v1"`), `kek_reference` (Keychain
   service/account + KEK version), `schema_version` (an integer, for the `ConnectorCredential` document
   shape itself, independent of the algorithm version — so a future FIELD-shape change doesn't need to be
   conflated with an algorithm-ALGORITHM change).
2. **Why it fits:** combining ciphertext+tag matches exactly what `cryptography.hazmat.primitives.ciphers.
   aead.AESGCM.encrypt()` returns as a single `bytes` value (GENERAL KNOWLEDGE of this specific, well-known
   Python library's own documented API — not independently re-verified live in this task, since the library
   isn't installed yet, §21.3) — storing it as one field avoids an extra, error-prone manual split/rejoin
   step at every encrypt/decrypt call site.
3. **Alternatives/trade-offs:** storing the tag in its own separate field was considered — marginally more
   "explicit" in the document shape, but requires the application code to manually concatenate/split
   ciphertext and tag around every call to the underlying library anyway (since that's how the library's
   own API works), adding a manual step with no corresponding safety benefit. Rejected as unnecessary
   complexity for this specific, chosen library; **this choice is itself conditional on which crypto
   library is actually selected at build time (§21.5's own disclosed HYPOTHESIS) — if a different library
   with a different native API shape is chosen instead, this recommendation should be re-examined, not
   blindly kept.**
4. **AAD binding (carried forward from §21.5, restated precisely here):** the credential ciphertext's AAD
   is the connector's own `_id` (as bytes) concatenated with `credential_type` — binding that specific
   ciphertext cryptographically to the specific connector AND credential kind it belongs to, so a
   ciphertext blob copied into a different document (by bug or malicious direct write) fails authentication
   outright. The wrapped-DEK's own AAD is the `ConnectorCredential` document's own `_id` — binding the
   wrapped key to its own row. Neither AAD value is secret; AAD is authenticated but not encrypted, by
   AES-GCM's own design (GENERAL KNOWLEDGE) — it must never itself contain the credential value or any
   secret.
5. **How tested:** §21.7 test 3 (round trip, including AAD) and test 4 (tampering) — both fully
   deterministic, no real Keychain needed; a dedicated test should additionally assert that swapping a
   ciphertext's AAD (simulating the cross-document-substitution attack) fails decryption, extending test 4.
6. **Owner approval required:** yes for the field layout; the AAD binding itself is closer to already-
   decided (restates §21.5) — **PROPOSED — AWAITING OWNER APPROVAL** for both, not claimed approved.

### P3.2.4-D9 — Real-machine acceptance criteria

**Recommendation: the exact experiments below, each a precise, falsifiable procedure on THIS confirmed
pilot machine — required before P3.2.4 can be considered complete, regardless of any owner approval of the
decisions above.**

| # | Experiment | Procedure (summary) | Pass condition |
|---|---|---|---|
| 1 | Initial KEK creation exactly once | Run the real create-or-retrieve function twice in quick succession (two processes or two sequential calls with no cache between them) against a REAL, newly-created Keychain item | Exactly one item exists afterward; both calls return the identical key bytes; no duplicate-item error surfaces as a user-visible failure |
| 2 | Existing KEK retrieval | With the item from #1 present, call retrieval again, in a fresh process | Same bytes returned; no new item created; no prompt appears |
| 6 | Unattended service startup after reboot | Create a real LaunchAgent (as part of running this specific experiment, not as a standing service), reboot the machine, do NOT log in interactively, confirm whether the LaunchAgent's own process can retrieve the KEK | Either: retrieval succeeds with no GUI prompt, OR the service fails into the documented `needs_reauth` path cleanly — anything else (a hang, a crash, a silent plaintext fallback) is a FAIL |
| — | No active GUI session (distinct from #6) | With the LaunchAgent still loaded, log out of the GUI session entirely (not just lock the screen) while the service is expected to keep running, attempt retrieval | Same pass condition as #6 — this is deliberately tested as its own case because "logged in but no GUI session" and "never logged in since boot" are not guaranteed to behave identically (GENERAL KNOWLEDGE caveat, not assumed) |
| — | Process restart (deterministic + real) | Kill and restart the real backend process while the real Keychain item exists | Retrieval succeeds identically post-restart; confirms no hidden in-memory-only caching |
| 7 | Locked Keychain | Deliberately lock the login keychain (`security lock-keychain`) while the item exists, attempt retrieval, then unlock and retry | Locked attempt fails safely into the documented path (no crash, no hang); post-unlock retry succeeds |
| 8 | Missing KEK | Delete the real test item (`security delete-generic-password`), attempt to decrypt a credential whose DEK was wrapped under it | Fails into `needs_reauth`; no new KEK silently created; error signature matches the already-confirmed `errSecItemNotFound`/exit 44 (§21.3, VERIFIED-LIVE) |
| 9 | KEK rotation / DEK re-wrap | Create a second real KEK item, re-wrap a real test DEK from the first to the second, confirm the credential ciphertext bytes are untouched | `ciphertext`/`nonce` byte-identical before/after; decryption under the NEW KEK succeeds |

**Deterministic application tests (no real machine needed, already specified in §21.7): 3 (round trip), 4
(tampering), 5's logic half (restart caching), 7's logic half (locked/unavailable handling), 8's logic half
(missing-KEK handling), 9's logic half (rotation logic) — these remain pure, mockable, CI-safe tests,
unaffected by this section.**

**Experiments that must run on the actual Mac mini, not performed by this task (explicitly out of scope,
would alter machine state): all rows in the table above.** Each is a precise, written-down procedure now —
this section's own deliverable — not performed here.

### P3.2.4 decision summary table

| Decision | Recommendation | Owner approval status | Requires real-machine validation |
|---|---|---|---|
| D1 — Keychain item type | Generic-password, not SecKey | **OWNER APPROVED (2026-12-14)** | No |
| D2 — Accessibility class | `AfterFirstUnlockThisDeviceOnly` | ~~PROPOSED~~ — **superseded, see §23.2: `WhenUnlockedThisDeviceOnly` OWNER APPROVED (2026-12-14)** | **Yes** |
| D3 — Deployment model | Stay interactive now; LaunchAgent if ever built | **OWNER APPROVED (2026-12-14)** | Yes, for the future LaunchAgent half only |
| D4 — Access-control mechanism | `security` CLI wrapper, not a native binding | ~~PROPOSED~~ — **refined, see §23.4: read/write split OWNER APPROVED (2026-12-14)** | **Yes — least-certain item in this document** |
| D5 — Retry policy | Bounded background retry only; no blind request-time retry | **OWNER APPROVED (2026-12-14)** | No |
| D6 — Backup/restore | No plaintext KEK export, ever; reauth is the universal recovery path | **OWNER APPROVED (2026-12-14)** | No (same code path as D9 test 8) |
| D7 — Credential taxonomy | Three types: access token, refresh token, api key | **OWNER APPROVED (2026-12-14)** | No |
| D8 — Ciphertext layout | Tag combined with ciphertext; nonce separate; AAD = connector_id + credential_type | ~~PROPOSED~~ — **refined, see §23.5: version field + unique index OWNER APPROVED (2026-12-14)** | No |
| D9 — Acceptance criteria | The 8-row experiment table above | **OWNER APPROVED (2026-12-14)** | N/A — this IS the real-machine plan |

**No decision above is `BLOCKED`** — every one of the nine can be recommended today; D2 and D4 specifically
cannot be CONFIRMED without the real-machine experiments in D9, but that is a validation gap, not a
dependency blocking the recommendation itself. (Contrast with D3 workspace-deletion in §19/§20, which
remains genuinely `BLOCKED` on an external, separately-tracked P3.1 decision — unrelated to this section.)

### Updated P3.2.4 readiness classification

**Unchanged in substance from §21.10, now sharpened:** the deterministic ~80% (data model, D7/D8's field
shapes, the crypto lifecycle, tests 3/4/8/9 and the logic halves of 2/5/7) may be authorized to build once
the owner approves D1/D5/D7/D8 (none of which need a real-machine experiment to confirm). **D2 and D4 — the
accessibility class and the access-control mechanism — remain the two genuine go/no-go unknowns**, and
P3.2.4 cannot be considered complete or ready for owner acceptance until D9's experiment table is actually
run on this machine and its results reported, specifically experiments 6 and the "no active GUI session"
row, which validate D2 and D4 directly. This is a REFINEMENT of §21.10's classification, not a reversal of
it — the same split verdict holds, now with nine named, individually-approvable decisions instead of one
general risk statement.

**Implementation authorization, unchanged discipline:** this section does not authorize implementation. A
separate, explicit "authorize P3.2.4 implementation" request remains required, and even then, completion
requires D9's real-machine results as part of the milestone's own acceptance report — not something any
amount of additional documentation can substitute for.

## 23. P3.2.4-D2/D4/D8 security re-review and refined recommendations (2026-12-14)

**Status: every finding below is PROPOSED — AWAITING OWNER APPROVAL. Nothing here is implemented or
owner-approved.** This section **refines** §22's D2, D4, and D8 — it does not overwrite them. Where the
recommendation below differs from §22's original text, that difference is stated explicitly, with the
reasoning that changed it; §22's own entries remain in place as the historical record of what was first
proposed. GENERAL KNOWLEDGE claims below are Apple's documented Keychain Services behavior, not
independently re-verified by a live call in this review; no Keychain item was created, modified, locked,
or unlocked to produce this section.

### 23.1 Accessibility-class comparison across all four scenarios (D2)

| Class | Reboot (before first unlock) | First unlock (this session) | No GUI session afterward | Keychain explicitly locked |
|---|---|---|---|---|
| `WhenUnlockedThisDeviceOnly` | Inaccessible | Accessible while unlocked | **Inaccessible** — by definition, access requires an actively-unlocked session at the moment of the call | Inaccessible |
| `AfterFirstUnlockThisDeviceOnly` | Inaccessible | Accessible, and GENERAL KNOWLEDGE says it stays accessible across a subsequent *screen lock* (session still running) without needing re-unlock | **Genuinely unresolved** for a *full logout* specifically (§23.1.1) — this is the exact thing a real experiment must settle, not assumed either way | Inaccessible — an explicit keychain lock overrides accessibility class entirely, for every class |
| `AlwaysThisDeviceOnly` (deprecated) | Accessible | Accessible | Accessible | Accessible regardless of lock state |
| `WhenPasscodeSetThisDeviceOnly` | Inaccessible | Accessible while unlocked, same window as `WhenUnlocked` | Inaccessible | Inaccessible, and the item is invalidated outright if the account password is ever removed |

**23.1.1 The precise, previously-underspecified distinction this review adds:** "no GUI session" is not one
state. At least three are meaningfully different, and §21/§22's original text did not separate them clearly
enough:
- **Screen locked, session still running** (fast user switching, or simply walking away) — GENERAL
  KNOWLEDGE strongly suggests `AfterFirstUnlock` survives this, since the underlying login session and its
  keychain-unlock state are not torn down.
- **Full logout, same user, no reboot** — GENERAL KNOWLEDGE is genuinely less certain here: logging out
  plausibly tears down the per-session keychain-unlock state the same way a lock would, but macOS's own
  documentation (written primarily from an iOS device-lock framing) does not crisply describe this specific
  macOS per-user-login-keychain case. **Not assumed either way — this is precisely why `AfterFirstUnlock`
  "accessible in every unattended configuration" must not be assumed (per this task's own instruction) and
  precisely what D9's "no active GUI session" experiment row exists to settle.**
- **A LaunchDaemon, pre-login, no user session has ever existed since boot** — the item is inaccessible
  under any `ThisDeviceOnly` class tied to a specific user's login keychain, full stop; this scenario would
  need an entirely different architecture (a system keychain, not a user's login keychain) and is already
  the reason §22-D3 recommends LaunchAgent over LaunchDaemon, unchanged by this review.

**Rejected outright, not reconsidered:** `AlwaysThisDeviceOnly` — deprecated by Apple, accessible even while
locked, which meaningfully weakens the "device must be unlocked" protection this design exists to provide,
purely to sidestep the unattended-access problem rather than solve it properly. Using a deprecated class for
a security-critical KEK trades a real, understood risk for an unearned convenience — not recommended at any
point in this document, including here.

### 23.2 Refined D2 recommendation — supersedes §22-D2's original choice

**Refined recommendation: `kSecAttrAccessibleWhenUnlockedThisDeviceOnly` for the CURRENT milestone, not
`AfterFirstUnlockThisDeviceOnly`.**

**Why this changes §22's original recommendation:** §22-D2 originally picked `AfterFirstUnlock` to support
a *future* unattended mode. §22-D3, in the SAME document, already recommends staying fully interactive for
now and explicitly defers building any LaunchAgent to a separate, not-yet-authorized future milestone.
Picking the MORE PERMISSIVE accessibility class today, for a capability that isn't being built today,
accepts a wider exposure window (accessible across a screen-lock without re-unlocking) for zero present
benefit — the opposite of the "narrowest scope the feature actually needs" principle this document already
applies elsewhere (P3.1 §7's calendar-scope recommendation is the same reasoning, extended here).
`WhenUnlockedThisDeviceOnly` fully satisfies today's actual, confirmed operating model (§21.3, VERIFIED-
LIVE: the API only ever runs inside an interactive, logged-in, unlocked session; no LaunchAgent exists).

**Migration path, not a one-way door:** switching to `AfterFirstUnlock` later, if an unattended mode is
separately authorized, means creating a NEW Keychain item under the new accessibility class and re-wrapping
every existing DEK under it — mechanically identical to the KEK-rotation operation already designed and
tested in §21.5/§21.7 test 9. There is no sunk cost in choosing the stricter class now.

1. **Trade-off:** `WhenUnlocked` is strictly safer today; it would need to be swapped (via the already-
   designed rotation path) before any future unattended mode could work at all — a known, bounded, already-
   planned-for cost, not an open risk.
2. **Security implications:** narrower exposure window than `AfterFirstUnlock` — the KEK is retrievable
   only while the session is actively unlocked, matching the actual threat model of a machine that is
   sometimes locked while still logged in.
3. **How tested:** unchanged — §21.7 test 2 (retrieval) is accessibility-class-agnostic at the application
   level; confirming the class's own real-world behavior is D9's job, not a mock's.
4. **Owner approval: OWNER APPROVED (2026-12-14).** `WhenUnlockedThisDeviceOnly` is the approved
   accessibility class for P3.2.4, superseding §22-D2's original `AfterFirstUnlock` pick. **Approval of the
   choice does not satisfy D9** — the real-machine experiments remain required before this is considered
   validated, unchanged by this approval.

### 23.3 `/usr/bin/security` subprocess security review (D4)

**Process isolation:** `/usr/bin/security` runs as a separate, short-lived child process. The Keychain ACL
check happens against `/usr/bin/security`'s OWN code-signing identity at the moment it calls the underlying
Security framework API — **not** against the Python process that spawned it. Pre-authorizing `/usr/bin/
security` (e.g. `-T /usr/bin/security`) therefore authorizes *anything on this machine that can invoke
`/usr/bin/security` with the right service/account strings* to read the item without a prompt, not only
this specific backend. This is a real, disclosed broadening of the trust boundary, not a detail to gloss
over — stated plainly in §22-D4's own original text as a trade-off for ACL stability against the ad-hoc-
signed interpreter; this review confirms that framing is correct and sharpens it.

**ACLs:** confirmed above — coarser than scoping to this specific app, in exchange for a stable trust
anchor (`/usr/bin/security` itself doesn't change on a `brew upgrade python@3.15`, unlike this backend's
own interpreter, §22's own VERIFIED-LIVE finding).

**Secret exposure through arguments — the most concrete finding in this review:** `security find-generic-
password ... -w` returns the secret on **stdout**, captured by the parent process via a pipe — this does
**not** appear in `ps`/process-table output, since stdout is not part of a process's argv. **However,**
`security add-generic-password -w <password> ...` (the one-time KEK-CREATION path, §21.7 test 1) passes the
secret as a command-line **argument** — and macOS's `ps`/`ps aux`-equivalent commands display full argv for
any process on the machine, visible to **any local user**, for the lifetime of that short-lived process
(typically milliseconds, but a real, non-zero window; some logging/auditing/crash-reporting tools also
capture full command lines independent of `ps`). **This is a genuine exposure path for the KEK at
creation time specifically — reads are safe via stdout capture; the one-time write is not, if done via
`-w`.** Whether the `security` CLI's `add-generic-password` subcommand accepts the password via stdin
instead of `-w` is **not confirmed by this review** (GENERAL KNOWLEDGE does not settle this with certainty)
— flagged as a build-time verification item, not assumed either way.

**Secret exposure through environment:** passing the KEK via an environment variable to the subprocess is a
smaller, but still real, exposure surface — environment variables are not shown by default `ps` output, but
**are** readable by the same user (`ps eww <pid>` on macOS shows a process's own environment) and trivially
by root. Not recommended as a mitigation for the argv problem above; it narrows the audience, it does not
eliminate it.

**Secret exposure through files — an explicit, absolute rule, not a preference:** never write the KEK to a
temporary file under any circumstance, for any step of this design, regardless of what the `security` CLI
does or doesn't support. A temp file is disk-resident plaintext key material, exactly what the already-
approved non-negotiable rule forbids (P3.1 §11/§21.1) — even with restrictive permissions and immediate
deletion, it can survive a crash between write and delete, and is more forensically recoverable than a
stdin pipe or a brief argv window. If stdin is unavailable for the create path, the correct fallback is a
**native API call** (PyObjC or a ctypes binding to Security.framework's `SecItemAdd`), passing the secret as
an in-memory buffer that never touches argv, environment, or disk — not a temp file, under any framing.

**Secret exposure through logs:** extends the already-stated logging discipline (§21.5/§21.8) with one
concrete, easy-to-make mistake this review calls out explicitly: **never log the full argv of any `security`
subprocess invocation that could contain or have contained the KEK** — a reflexive `logger.debug("running:
%s", " ".join(cmd))` added during development would itself be the leak, even at DEBUG level, even
temporarily. This must be a code-review-time discipline, not something a library choice alone prevents.

### 23.4 Refined D4 recommendation — split by operation, supersedes §22-D4's single blanket choice

**Refined recommendation: use the `security` CLI (subprocess, stdout-captured) for every KEK *read*
(retrieval); do NOT use `-w`-argument-based CLI invocation for the one-time KEK *create* step — use a
native API call (PyObjC/ctypes `SecItemAdd`) for creation instead, specifically to avoid the argv-exposure
window identified in §23.3. If a stdin-based `security add-generic-password` path is confirmed to exist at
build time, that would also satisfy this requirement and may be simpler than a native binding — not decided
here, flagged as a build-time choice between two options that both avoid the argv problem.**

1. **Why this changes §22's original recommendation:** §22-D4 recommended the `security` CLI as a single,
   blanket mechanism for "Keychain access" without distinguishing read from write. This review found that
   reads and the one-time write have genuinely different exposure profiles (stdout vs. argv) — the
   blanket recommendation was safe for the far more frequent operation (reads) but not demonstrably safe
   for the one, rare, high-value operation (creating the KEK itself) without further verification.
2. **Alternatives/trade-offs:** doing EVERYTHING via a native binding (PyObjC/ctypes) end-to-end would avoid
   the read/write split's own added complexity (two code paths instead of one) — rejected as the sole
   approach because it discards the ACL-stability benefit §22-D4 already identified for CLI-based reads
   (the native binding would need the Python interpreter's own, unstable ad-hoc signature trusted directly,
   reopening the exact fragility problem §22-D4 exists to avoid). The split keeps the stable CLI path for
   the frequent, lower-risk operation and accepts a small amount of native-binding complexity only for the
   rare, higher-risk one.
3. **Security implications:** closes the one concrete, non-theoretical secret-exposure path this review
   found; does not change the ACL-breadth trade-off already disclosed in §22-D4/§23.3 (still coarser than
   per-app scoping, still the accepted cost of ACL stability).
4. **How tested:** §21.7 test 1 (KEK creation) should additionally assert, at build time, that the create
   path's own implementation never shells out with the secret as a `-w` argument — a structural/code-level
   check, not a runtime behavior mockable today without the real implementation existing.
5. **Owner approval: OWNER APPROVED (2026-12-14).** The read/write split (CLI for reads, native API/
   confirmed-stdin for creation, never `-w`-argument creation) is the approved mechanism for P3.2.4,
   superseding §22-D4's single-mechanism framing. **Approval does not satisfy D9** — the real ACL
   experiment remains required; this is still the least-certain item in the whole document even approved.

### 23.5 D8 AAD uniqueness — verified against the actual data model, with two findings

**Verification result: D8's AAD design correctly prevents cross-connector and cross-type substitution. It
does NOT, as originally stated, uniquely bind to a specific temporal *version* of a credential — and the
data model is missing an index that D8's own AAD scheme implicitly assumes exists. Both are real,
addressable gaps, not blocking, flagged for explicit owner decision rather than silently fixed.**

**Finding 1 — cross-connector/cross-type binding: confirmed sound.** The credential ciphertext's AAD
(`connector_id` + `credential_type`) means a ciphertext blob copied into a DIFFERENT connector's document,
or mislabeled with a different `credential_type`, fails authentication outright — verified correct by
re-reading §21.4's field list against §22-D8's own AAD description; no gap found here.

**Finding 2 — version binding: a real gap, not previously stated precisely enough.** §21.4's own field list
(`created_at`/`updated_at`/`rotated_at`, no `version` field) implies credentials are updated **in place** —
a token refresh overwrites the SAME document's `ciphertext`/`nonce`/`updated_at`, never creating a new
`_id`. Because the credential ciphertext's AAD is only `connector_id` + `credential_type` — both of which
are **invariant across every refresh of the same logical credential slot** — the AAD is **identical before
and after a refresh**. AES-GCM's authentication tag proves a ciphertext+AAD pair is internally consistent
and unmodified; it has no notion of "newer" or "older." **An old, previously-valid ciphertext for that same
(connector, type) pair would still pass authentication if reintroduced** (e.g. a buggy retry writing back a
cached value, or a partial/targeted direct-write attack that swaps only the `ciphertext` field while leaving
`connector_id`/`credential_type` untouched) — the AAD as designed cannot distinguish that from the genuine
current value.

**What this gap does NOT mean, stated precisely, not overclaimed:** no AAD scheme can prevent a fully
atomic, internally-consistent rollback of an ENTIRE document to an earlier, equally-valid snapshot (e.g.
restoring an old backup of that one row wholesale) — that is a monotonicity/audit problem outside AES-GCM's
own scope, and outside what this document has ever claimed AAD solves. What AAD-plus-versioning CAN add is
protection against **mixing** fields from different points in time within the same slot — forcing an
attacker (or a bug) to replace the whole row consistently rather than splice in a stale ciphertext alone.

**Recommendation: add a monotonic marker to the credential ciphertext's own AAD — `updated_at` or a
dedicated integer `version` field (incremented on every write), in addition to `connector_id` and
`credential_type`.** A dedicated integer counter is preferable to reusing the raw `updated_at` float for
this purpose — exact equality matching on a float timestamp is a subtler, more error-prone basis for a
security check than an integer that only ever increases by exactly one. **This does not change the
DEK-wrap's own AAD** (`ConnectorCredential._id`, §21.4/§22-D8) — the DEK is expected to remain stable across
ordinary token refreshes (only the credential ciphertext changes on a refresh; the DEK itself only changes
on an actual KEK rotation, §21.5), so the DEK-wrap's AAD has a genuinely different, lower version-
sensitivity need than the credential ciphertext's own AAD — a real, disclosed asymmetry, not an oversight.

**Finding 3 — a missing index, exposed by this review of D8's own assumption.** D8's AAD scheme implicitly
assumes **exactly one** `ConnectorCredential` document exists per `(connector_id, credential_type)` pair —
§21.4's proposed data model does not state a unique index enforcing this. Without one, nothing prevents two
documents sharing the same AAD-contributing fields (e.g. a race during credential creation), which would not
itself break AES-GCM's own per-document authentication, but would leave the application with an ambiguous
"which one is current" question matching exactly the kind of ambiguity `workspace_memberships` and
`connector_permissions` already prevent with their own unique compound indexes (P3.2.1/P3.2.3, VERIFIED-
REPO precedent). **Recommendation: add a unique index on `(connector_id, credential_type)` to
`connector_credentials` when that collection is built** — not created now (no collection exists), proposed
for §21.4's own data model.

**Byte-layout implementation detail, restated precisely for the AAD fields specifically:** AAD must be
constructed from an unambiguous, fixed encoding (e.g. length-prefixed fields, or a hash of a structured
representation) — never naive, undelimited concatenation of variable-length byte strings, since
`"AB"+"C"` and `"A"+"BC"` would otherwise produce identical AAD bytes for different logical inputs. Not
previously stated this precisely in §21.5/§22-D8; flagged here as a build-time implementation requirement,
not a new design decision.

**How tested, for both findings:** extends §21.7 test 3 (round trip) and test 4 (tampering) — a new test
should assert that an old (ciphertext, `version`) pair, valid at creation time, fails authentication once
the stored `version` has advanced past it (Finding 2); a new test should assert that creating two documents
for the same `(connector_id, credential_type)` pair raises a `DuplicateKeyError`, mirroring `add_member`'s
own precedent (Finding 3). Both fully deterministic, no real Keychain needed.

**Owner approval: OWNER APPROVED (2026-12-14).** Both the `version`-field addition to the credential
ciphertext's AAD and the new unique `(connector_id, credential_type)` index are approved for §21.4's data
model. No real-machine validation is required for either — both are pure application/data-model logic,
fully testable deterministically (§23.5's own test plan).

### 23.6 Updated decision-status summary (this review only — §22's table is not rewritten)

| Decision | §22 original | §23 refinement | Status |
|---|---|---|---|
| D2 — Accessibility class | `AfterFirstUnlockThisDeviceOnly` | **Superseded: `WhenUnlockedThisDeviceOnly` for now**, migration path to `AfterFirstUnlock` deferred to any future unattended milestone | **OWNER APPROVED (2026-12-14)** — real-machine validation (D9) still required |
| D4 — Access-control mechanism | `security` CLI, blanket | **Refined: CLI for reads; native API (or a confirmed stdin path) for the one-time create, never `-w`-argument creation** | **OWNER APPROVED (2026-12-14)** — real-machine validation (D9) still required, least-certain item |
| D8 — AAD/byte layout | `connector_id` + `credential_type` only | **Add a `version` field to the credential ciphertext's AAD; add a unique `(connector_id, credential_type)` index; unambiguous AAD encoding** | **OWNER APPROVED (2026-12-14)** — no real-machine validation needed |

**No finding in this section is `BLOCKED`.** All three remain fully resolvable by owner decision alone,
without a real-machine experiment — D9's own experiment table (§22) is unchanged by this review and remains
the separate, still-required gate for D2's and D4's real-world confirmation regardless of which specific
accessibility class or access mechanism is ultimately approved.

**Implementation authorization: unchanged.** This section recommends refinements to a still-unauthorized
milestone; it does not authorize building anything.

## 24. P3.2.4 implementation record (2026-12-14)

**Authorized and implemented, this update.** All nine `P3.2.4-D` decisions (§22/§23) are `OWNER APPROVED`.
Implementation covers the deterministic, machine-independent layer only — the real-machine experiments
(D9) were not performed and are not satisfied by this record; KEK *creation* against a real Keychain item
was not performed, per D4's own disclosed gap (below).

**Files added:** `app/credentials.py` (envelope encryption: `encrypt_credential`/`decrypt_credential`,
`wrap_dek`/`unwrap_dek`, `create_credential`/`update_credential`/`decrypt_credential_for_internal_use`,
`rotate_kek`, `delete_credentials_for_connector`, the `KeychainKEKStore` protocol and its real
`CLIKeychainKEKStore` implementation); `tests/test_credentials.py` (26 tests).

**Files modified, minimally, each an authorized, narrow touch-point:** `app/connectors.py`
(`revoke_connector` now also calls `credentials.delete_credentials_for_connector` — the exact extension
§20.7 already anticipated when P3.2.3 was accepted; one new import, three new lines, nothing else in that
function or file touched); `app/db.py` (one new unique index on `connector_credentials(connector_id,
credential_type)` — SS23.5 Finding 3); `requirements.txt` (`cryptography>=42` added — **owner-confirmed
via explicit question before installing**, since "no dependency installation" had been a standing
restriction across every P3.2.4 preparation task and was not unambiguously lifted by the terse
authorization message alone). `app/workspaces.py` and `app/routers/connectors.py`: **zero lines changed**
— no router was touched, matching the non-negotiable "credential access stays internal, never exposed
through HTTP" rule (confirmed by a structural test, `test_decrypt_credential_for_internal_use_never_
appears_importable_from_a_router`, asserting `app/routers/connectors.py`'s own source never mentions
`credentials`).

**D4's disclosed implementation gap, carried forward exactly as designed, not silently resolved:**
`CLIKeychainKEKStore.retrieve()` is fully implemented (reads via `security find-generic-password -w`,
stdout-captured, base64-decoded). `CLIKeychainKEKStore.create()` raises `NotImplementedError` naming the
exact open question (native API vs. a confirmed stdin path, neither built or verified against a real
Keychain) — this is the honest, disclosed state, not a bug. Every test exercising KEK creation,
rotation, or failure-handling logic uses an injectable `_MockKeychainKEKStore` test double instead; the
real store's read path is covered by one structural test confirming it reaches the live, previously-
verified `errSecItemNotFound` signature for a definitely-nonexistent item (macOS-only, `skipif`-guarded for
portability) — no Keychain item was created, modified, or deleted by any test.

**D8's fix, verified by test, not just described:** `_credential_aad` now includes `version`;
`test_stale_ciphertext_cannot_be_replayed_after_a_version_bump` proves an old ciphertext fails
authentication once the stored version has advanced, and still succeeds against its own original version
— confirming `version` is genuinely part of the authenticated context, not decorative. The DEK-wrap's own
AAD (`_dek_wrap_aad`, bound only to the credential document's `_id`) is proven stable across an ordinary
refresh by `test_dek_wrap_aad_is_stable_across_an_ordinary_refresh` — the disclosed asymmetry (SS23.5) is
now a tested property, not just an assertion.

**D5/D6 enforcement, verified by test:** a missing KEK, a locked/access-denied KEK, and a corrupted
ciphertext each mark the credential `needs_reauth` and leave the stored ciphertext byte-for-byte untouched
(`test_missing_kek_marks_credential_needs_reauth_not_a_new_kek` asserts this explicitly) — no code path in
`app/credentials.py` ever writes a new KEK value anywhere; `get_kek` never retries internally, matching
D5's "no request-triggered retry" rule exactly (the approved background-health-check retry parameters, 3
attempts / 30s backoff, are recorded in §22-D5 but not built here — no background health-check process
exists in this codebase to attach them to).

**Security tests:** AAD cross-connector and cross-type substitution rejection; the version-replay fix
above; unique-index duplicate rejection; credential-type allowlist rejection; a `caplog`-based test
proving no plaintext secret or ciphertext bytes appear in logs after a deliberately-triggered decrypt
failure; the structural router-isolation test above.

**Test results:** focused — `pytest tests/test_credentials.py -q` → **26 passed**. Combined with
`test_connectors.py`/`test_connectors_api.py`/`test_workspaces.py`/`test_workspaces_api.py` (118 passed,
unchanged, confirming the `revoke_connector` extension broke nothing in the already-accepted P3.2.3
surface). Full regression — `pytest -q` → **937 passed, 4 skipped** (baseline before this task: 911
passed, 4 skipped — **+26 net, zero regressions, zero failures**).

**Git integrity:** branch `pre-asr-readiness` throughout; no staging, commit, push, reset, stash, clean, or
branch switch at any point. Baseline (85 status lines) compared after implementation: exactly 3 new lines
— `requirements.txt` flips from clean to modified (the one, owner-confirmed dependency addition);
`app/credentials.py` and `tests/test_credentials.py` appear as new untracked files under the
already-untracked `scriptliv_api/` tree. `app/connectors.py` and `app/db.py` remain on the untracked list
exactly as before (already there pre-task, now with additional uncommitted lines). `app/workspaces.py` and
`app/routers/connectors.py` have zero diff. No Phase 1/2 record, Cashfree/Stripe file, or Canary/Svarah
file was opened. No real Keychain item was created, modified, or deleted at any point in this task.

**Known limitations, restated plainly:** KEK creation against a real Keychain item does not exist yet
(D4's disclosed gap); none of D9's real-machine experiments were performed (reboot, logout, locked
Keychain, live rotation against a real KEK); the approved retry/backoff parameters (D5) are recorded but
have no background health-check process to run them yet; `kek_reference` is a plain string with no
real KEK-versioning registry behind it (sufficient for this milestone's own scope, not a gap this
milestone needs to close).

**Acceptance recommendation:** the deterministic layer, as implemented, meets the governing P3.2 §15
criteria 8-9 (credential records never expose plaintext tokens, proven by the structural/caplog tests
above; token revocation prevents future use, proven by the connector-revocation integration test) for
everything that does NOT require a real Keychain. **This is a recommendation only — P3.2.4 is NOT marked
owner-accepted by this document**, and specifically **cannot be** fully accepted until D9's real-machine
experiments are run and reported, per §21.10/§22's own readiness classification, unchanged by this
implementation.

## 25. P3.2.4 — initial KEK creation implementation (2026-12-16)

**Authorized and implemented, this update, scoped exactly to the one remaining gap §24 disclosed:**
`CLIKeychainKEKStore.create()` and the new `get_or_create_kek()` initializer. No other part of P3.2.4 was
touched; no architecture decision was reopened.

**New VERIFIED-LIVE evidence (this exact machine, read-only — `security add-generic-password -h` and
`man security`, no Keychain item created, modified, or deleted to obtain either):**
- `security add-generic-password -h` states, verbatim: *"Use of the -p or -w options is insecure. Specify
  -w as the last option to be prompted."* — Apple's own documented safe-input convention, confirming a
  stdin-based path for KEK creation genuinely exists (resolving §23.3/§23.4's own "neither confirmed"
  uncertainty) and that `-w` with a trailing value is the exact thing to avoid.
- **New finding, not previously known:** neither `-h` nor `man security` documents any option to set
  `kSecAttrAccessible` on an item created via this CLI subcommand. **This CLI tool cannot set the approved
  D2 accessibility class (`WhenUnlockedThisDeviceOnly`) at all.** Per this task's own explicit instruction
  ("if the selected native API cannot reliably enforce the approved accessibility and access-control
  requirements, stop and report the limitation rather than weakening security"), this is reported here as
  a real, disclosed, UNRESOLVED gap — not silently absorbed, not worked around by guessing at an
  undocumented flag, and not treated as satisfied by this implementation.

**What this implementation DOES satisfy — the secret-exposure requirements, fully:** `create()` now calls
`security add-generic-password` with `-w` as the LAST argument (no value following it) and supplies the
base64-encoded KEK via `subprocess.run(..., input=...)` — the secret never appears in argv (`ps`-visible
to any local user), never touches a temp file (asserted structurally by
`test_credentials_module_never_uses_a_temp_file`), and is never logged (verified by
`test_no_secret_material_in_logs_during_initialization`). `test_cli_create_never_passes_kek_via_argv`
proves this directly, with `subprocess.run` mocked so the real Keychain is never touched.

**What this implementation does NOT satisfy, stated plainly:** whether `security`'s own "-w as last
argument → prompt" mechanism actually reads from a non-interactive piped stdin (as `subprocess.run`'s
`input=` provides) versus requiring a real, attached TTY is **not verified** — this is precisely one of
D9's required real-machine experiments (test 1), not performed here. **Nor does this implementation
enforce or verify the D2 accessibility class** — an item created through this path gets whatever
`security add-generic-password`'s own default is, unknown and unverified by this task.

**Exactly-once creation and concurrent-initialization handling:** `get_or_create_kek()` follows
`app/workspaces.py::_ensure_owner_membership`'s own accepted P3.2.1 precedent exactly — attempt
`retrieve()` first; only a `KEKNotFound` (never a `KEKAccessError`) leads to an attempted `create()`; if
`create()` fails for any reason, re-read via `retrieve()` rather than assuming failure — an existing,
readable KEK after a failed create means a concurrent initializer already won, which is treated as
success, never a second KEK. If the re-read also fails, the true state is genuinely unknown and
`KEKAccessError` is raised, chaining both failures. A freshly-created KEK is verified retrievable AND
byte-identical to what was generated before being reported as success.

**Explicit distinction between missing and inaccessible, enforced in code and tested directly:** a
`KEKAccessError` (locked, permission-denied) on the very first check propagates immediately and NEVER
triggers a create attempt — `test_get_or_create_kek_never_attempts_create_when_keychain_is_merely_locked`
proves this with a store whose `create()` raises `AssertionError` if ever called, confirming it genuinely
never is.

**Files modified, minimally:** `app/credentials.py` (`CLIKeychainKEKStore.create()` implemented;
`get_or_create_kek()` added; module docstring's D4 bullet updated to record both the resolved secret-
exposure mechanism and the new, disclosed accessibility-class gap). `tests/test_credentials.py` (one stale
test removed — `test_cli_keychain_store_create_is_deliberately_unimplemented`, since creation is no longer
unimplemented — ten new tests added). No other file touched.

**Test results:** focused — `pytest tests/test_credentials.py -q` → **36 passed** (26 existing + 10 net
new). Full regression — `pytest -q` → **947 passed, 4 skipped** (baseline before this task: 937 passed, 4
skipped — **+10 net, zero regressions, zero failures**).

**Git integrity:** branch `pre-asr-readiness` throughout; no staging, commit, push, reset, stash, clean, or
branch switch at any point. Git status is **byte-identical** to the pre-task baseline (88 lines) — both
modified files were already untracked/modified before this task; only their contents changed, no new
status line appeared. **No real Keychain item was created, modified, or deleted at any point** (confirmed
before and after via `security list-keychains -d user`: the single pre-existing login keychain, unchanged).

**Remaining D9 experiments, unchanged, none performed:** initial KEK creation against a REAL Keychain item
(test 1); reboot + unattended startup (test 6); no-active-GUI-session; process restart against a real
item; locked Keychain (test 7); missing KEK (test 8, application logic already proven via mock); KEK
rotation against a real item (test 9). **New prerequisite this task adds to D9's own scope:** confirming
whether `security add-generic-password`'s stdin-based prompt actually accepts piped (non-TTY) input, and
determining — separately — how to enforce the approved accessibility class, since the CLI cannot.

**Acceptance recommendation, unchanged:** P3.2.4 is implemented and tested for everything not requiring a
real Keychain. It is **NOT** marked owner-accepted. The newly-discovered accessibility-class gap is an
**additional**, explicit reason full acceptance must wait for real-machine work, resolving either via a
separately-built, separately-tested native Security.framework call, or an explicit owner decision to
accept the CLI's own default accessibility with its implications disclosed — neither decided here.

## 26. P3.2.4 Keychain accessibility gap — investigation and recommendation (2026-12-16)

**Read-only investigation only. No application code modified, no dependency installed, no real Keychain
item created, modified, or deleted.** Labels follow the document's own established convention: VERIFIED-LIVE
(a real, read-only command run on this confirmed pilot machine, no Keychain/system state changed), GENERAL
KNOWLEDGE (Apple's documented or well-established API/library behavior, not independently re-verified by a
live call in this task).

### 26.1 Native API investigation

**VERIFIED-LIVE, this machine:** the Xcode Command Line Tools and full Swift toolchain are present
(`xcode-select -p` → `/Applications/Xcode.app/Contents/Developer`; `swift --version` → Swift 6.4.2;
`which swift swiftc` → `/usr/bin/swift`, `/usr/bin/swiftc`).

**GENERAL KNOWLEDGE, Apple's documented Keychain Services model:** `kSecAttrAccessible` (the attribute
family that includes `kSecAttrAccessibleWhenUnlockedThisDeviceOnly`) belongs to the **newer, unified
`SecItem` API** (`SecItemAdd`/`SecItemCopyMatching`, querying/constructing a `CFDictionary` of attributes).
It is **not** exposed by the **older, legacy "Keychain Manager" API**
(`SecKeychainAddGenericPassword`/`SecKeychainFindGenericPassword`), which predates this attribute model and
has its own, different access-control concept (`SecAccess`/`SecACL` objects). This distinction matters
directly for §26.2 below: any integration path built on the legacy API, however convenient, **cannot**
set the approved accessibility class at all, regardless of how it is invoked from Python.

### 26.2 Python integration options, compared

| Option | Can it set `kSecAttrAccessible`? | New dependency? | Risk |
|---|---|---|---|
| ctypes → legacy `SecKeychainAddGenericPassword` | **No** — wrong API family (§26.1) | None (ctypes is stdlib) | Dead end for this specific requirement, regardless of simplicity |
| ctypes → unified `SecItemAdd` + hand-built `CFDictionary` | Yes, in principle | None (ctypes is stdlib) | **High** — manual `CFDictionary`/`CFString`/`CFData` construction and `CFRelease` memory management via raw ctypes is genuinely error-prone, and per this task's own restriction, cannot be exercised against a real Keychain item to catch a subtle mistake before it matters |
| PyObjC (`pyobjc-framework-Security`) | Plausibly yes (GENERAL KNOWLEDGE: PyObjC's bridgesupport mechanism typically exposes a framework's plain C functions, not only Objective-C classes/methods, and this specific package is commonly used for exactly this purpose in real-world code) | **Yes** — a new, fairly heavy dependency; exact API-surface fidelity for `SecItemAdd`/`kSecAttrAccessible` specifically not independently verified | Medium — would require the SAME kind of explicit, separate dependency-installation confirmation already needed once this milestone (§24) |
| **A small native Swift helper, invoked via subprocess** (recommended, §26.6) | **Yes, directly and officially** — Swift has first-class, type-checked, ARC-memory-managed access to exactly this API; Apple's own sample code for setting this attribute is predominantly Swift/Objective-C, not ctypes | **No new Python dependency** — the Swift toolchain is already present on this machine (VERIFIED-LIVE above), not something this task adds | Low for the cryptographic/API-correctness dimension; a new, small, Swift-language artifact in an otherwise Python codebase, flagged plainly in §26.5 |

### 26.3 CLI/native read-path compatibility

**GENERAL KNOWLEDGE, not independently re-verified by a live experiment in this task:** `security
find-generic-password` (the CLI) and `SecItemAdd`/`SecItemCopyMatching` (the native API) operate on the
same underlying Keychain storage and the same `kSecClassGenericPassword` item class — the CLI tool is
itself a thin wrapper over these same APIs. An item created via the native API, with `kSecAttrService`/
`kSecAttrAccount` values matching what the existing `CLIKeychainKEKStore.retrieve()` already queries for
(`-s`/`-a`), should be findable by it without any change to the existing read path. **This is a reasonable,
well-grounded expectation, not a proven fact** — confirming it end-to-end requires a real item to exist,
which this task does not create (§26.7).

### 26.4 Verifying the stored accessibility attribute

Two candidate verification methods, neither exercised in this task (both require a real item to inspect):
- **Native, most reliable:** `SecItemCopyMatching` with `kSecReturnAttributes: true` in the query returns a
  `CFDictionary` of the item's own stored attributes, including `kSecAttrAccessible` directly — the
  authoritative way to confirm what was actually set, straightforwardly callable from the same Swift helper
  recommended in §26.6 (a "verify" mode, not a separate tool).
- **CLI-based, unconfirmed:** `security dump-keychain` (VERIFIED-LIVE, `-h` text: `-a` dumps an item's
  access control list, `-d`/`-r` dump decrypted/raw item data) — note ACL (`-a`, which applications may
  access an item) is a **different** Keychain concept from `kSecAttrAccessible` (when, relative to device
  lock state, the item is available at all); whether `dump-keychain`'s own raw-attribute output renders
  `kSecAttrAccessible` in a readable form is plausible but **not confirmed** here. **This task deliberately
  did not run `security dump-keychain`** even read-only, because doing so against the real login keychain
  would enumerate the metadata of every real, unrelated item already stored there (saved Wi-Fi passwords,
  other applications' credentials, etc.) — broader than this investigation actually needs, and avoided out
  of caution, not because it was technically prohibited.

### 26.5 Access-control and secret-exposure implications

**Secret exposure:** the recommended Swift helper (§26.6) reads the KEK from its own stdin, exactly
matching the safety pattern already established and tested for `CLIKeychainKEKStore.create()` (§25) —
never a command-line argument, never a temp file, never logged. This property is independent of which
language performs the Keychain call.

**ACL stability — directly extends D4's own already-approved reasoning (§23.3/§23.4), not a new
principle:** invoking the helper as `swift <script-path>.swift` means the Keychain ACL check sees
`/usr/bin/swift` itself as the creating process — a stable, Apple-signed system binary, with the same
ACL-stability property already established for `/usr/bin/security`. **Precompiling the helper into a
standalone binary first (`swiftc`) would NOT have this property** — a custom-compiled binary produced on
this machine would be ad-hoc signed, exactly the same fragility already identified for this backend's own
Python interpreter (§22-D4's VERIFIED-LIVE `codesign -dv` finding) — recommended explicitly against, for
this reason, not merely for simplicity.

### 26.6 Recommendation: the smallest reliable implementation

**A small Swift script (not a new Python dependency, not hand-rolled ctypes/CFDictionary bindings, not a
precompiled binary), invoked via `swift <script-path>.swift` with the base64-encoded KEK supplied on its
own stdin, calling `SecItemAdd` with a dictionary including `kSecClass: kSecClassGenericPassword`,
`kSecAttrService`, `kSecAttrAccount`, `kSecValueData` (the secret), and `kSecAttrAccessible:
kSecAttrAccessibleWhenUnlockedThisDeviceOnly` explicitly.** This becomes a new implementation of the
existing `KeychainKEKStore` protocol's `create()` method — `CLIKeychainKEKStore.retrieve()` (already
implemented, tested, and unchanged) continues to serve reads; only the creation path changes. Exit code
and stderr (never containing the secret) signal success/failure, matching the existing subprocess-based
pattern in `app/credentials.py` exactly.

**Why this over the alternatives (§26.2):** it is the only option that (a) directly and officially supports
the exact attribute this milestone needs, (b) adds no new Python dependency, and (c) does not require this
task to write and trust untested, memory-sensitive ctypes/CoreFoundation code. Its only real cost — a
second, small source artifact in a different language — is disclosed plainly, not hidden.

### 26.7 The real-machine experiment this recommendation requires — NOT performed, authorization requested

**Exact procedure, for explicit approval before any of it runs:**
1. Write the small Swift helper script (application code — a separate, explicit implementation step, not
   performed by this read-only investigation).
2. Create exactly ONE real Keychain item via the helper, using a clearly-named **test** service/account
   (e.g. `com.snypar.scriptliv.test-accessibility-probe` / `test-probe-account`) — never the real
   `KEK_SERVICE`/`KEK_ACCOUNT` constants, so this experiment can never be confused with, or interfere with,
   a real KEK.
3. Confirm the test item is retrievable via the existing, unmodified `CLIKeychainKEKStore.retrieve()` /
   `security find-generic-password -w` (§26.3).
4. Confirm the stored `kSecAttrAccessible` value via the helper's own "verify" mode (`SecItemCopyMatching`
   with `kSecReturnAttributes`, §26.4) — the authoritative check.
5. **Delete the test item immediately afterward** (`security delete-generic-password -s ... -a ...`),
   leaving no residue on the real Keychain.

**This task does not perform any of the five steps above.** Per this task's own explicit instruction, this
section describes the experiment precisely and requests authorization — building the helper script,
creating the test item, and running the verification are each a separate, explicit, later decision.

**Status: PROPOSED — AWAITING OWNER APPROVAL**, for both the recommendation (§26.6) and the experiment
(this subsection). Not `BLOCKED`: nothing external prevents building and running this; it simply has not
been authorized yet. D9's own broader real-machine experiment set (§22) is unaffected and still separately
required.

## 27. Native Keychain access investigation, post-experiment (2026-12-16)

**Read-only, documentation-only.** No application code modified, no dependency installed, no real
Keychain item created, read, modified, or deleted in this task. Builds directly on the real-machine
evidence from the §26.7 experiment (authorized and run in the prior exchange), which is the one piece of
VERIFIED-LIVE ground truth this entire section reasons from.

### 27.1 Evidence from the §26.7 experiment, restated precisely

- `SecItemAdd`, called from a Swift script, successfully created a generic-password item with
  `kSecAttrAccessibleWhenUnlockedThisDeviceOnly` explicitly set (exit 0, `"created"`) — **the first real,
  positive evidence that the approved D2 accessibility class can actually be set at all**, resolving
  §26's own core open question.
- Reading that same item via `/usr/bin/security find-generic-password -w` — a **different** process from
  the one that created it — **hung for the full 10-second timeout** rather than succeeding or failing
  cleanly. A `SecurityAgent` process (macOS's GUI Keychain-authorization-prompt component) appeared at the
  exact moment of the hang.
- The Swift helper's own "verify" mode (`SecItemCopyMatching` + `kSecReturnAttributes`) was **never
  reached** — the driver script raised an exception on the hung step before getting there. **Whether the
  stored accessibility attribute reads back correctly is still, as of this task, unconfirmed by any real
  test.**
- The test item was subsequently removed manually (owner-confirmed); the real login keychain returned to
  its pre-experiment state; no `SecurityAgent` process remains running (re-confirmed at the start of this
  task, read-only `ps aux`).

### 27.2 Root-cause analysis: an ACL/identity mismatch, not an accessibility-class problem

**Two genuinely separate Keychain concepts, easy to conflate, kept distinct here as §26.4 already
flagged:** `kSecAttrAccessible` governs *when*, relative to device-lock state, an item's data is available
at all. A **separate** mechanism — the item's access-control list (which specific application identities
may read it *without* an interactive prompt) — governs *who* may read it without asking the user first.
**The observed hang is almost certainly the second concept, not the first.** GENERAL KNOWLEDGE: by
default, `SecItemAdd` grants trusted, no-prompt access only to the process that created the item; a
different process attempting to read it is, by design, met with an authorization request — normally a
GUI prompt a human answers, which is exactly what `SecurityAgent` appearing indicates was attempted.

**What this means concretely:** the original design (§25) assumed `/usr/bin/security` could read *any*
generic-password item uniformly, regardless of what created it. **That assumption is now disproven** for
items not created by `/usr/bin/security` itself. The fix is not to abandon the accessibility class or the
Swift-based creation path — both worked — but to **stop crossing the trust boundary**: use the same
creating/reading identity for both operations, rather than Swift for writes and the CLI for reads.

**Genuinely unresolved, not claimed as fact:** the *exact* mechanism by which the hang occurred — whether
Security framework attempted to show a real GUI prompt that got orphaned in this non-interactive session,
or whether some other interaction-required code path stalled without a fast-failing `errSecInteractionNot
Allowed` — is not fully characterized by this one data point. Both are consistent with what was observed;
distinguishing them precisely would need a further, separately-authorized real-machine test, not performed
here.

### 27.3 Can both operations avoid an interactive prompt in the intended process?

**Plausibly yes, if the same identity performs both — a hypothesis, not yet confirmed.** If the Swift
helper's *own* "verify"/retrieval mode (not `/usr/bin/security`) is used to read back an item the *same*
helper created, the creating-and-reading identity is the same, and the default "trust only the creator"
ACL behavior should not trigger a prompt. **This was never tested** — the §26.7 experiment's read step
used the CLI specifically, which is now understood to be the wrong comparison for this question. A new,
narrowly-scoped real-machine experiment (§27.7) is needed to confirm this directly, with a short,
mandatory timeout on every step regardless (§27.3's own lesson, independent of whether the hypothesis
holds): **never invoke a Keychain operation from backend code without an explicit, short timeout** — a
GUI-prompt-capable path hanging indefinitely, confirmed real by this experiment, must always degrade to a
bounded failure, never an unbounded hang, regardless of root cause.

### 27.4 Python integration options, re-compared with this new evidence

| Option | Assessment |
|---|---|
| **1. Swift helper via subprocess, same script/identity for create AND retrieve (recommended)** | Directly addresses the root cause in §27.2 — eliminates the cross-identity read that caused the hang, rather than working around its symptom. Matches the existing, already-tested `CLIKeychainKEKStore` subprocess pattern exactly (stdin-based secret passing, explicit timeouts, exit-code/stderr-based error signaling) — only the binary invoked changes, not the surrounding design. |
| **2. A persistent Swift helper process (long-running, IPC-based)** | **Not recommended.** KEK operations are inherently low-frequency (once at startup, occasionally per credential access) — the per-call Swift-interpreter startup cost (a real but modest latency, not independently benchmarked here) is very unlikely to matter at this frequency. A persistent process adds a genuinely new kind of long-running component this codebase does not otherwise have — its own supervision, crash-recovery, and IPC-framing concerns — solving a performance problem that has not been shown to exist. Rejected on YAGNI grounds, not a security objection. |
| **3. Native Python binding (PyObjC / ctypes)** | Unchanged from §26.2's own assessment: ctypes + hand-built `CFDictionary` remains high-risk and untestable without a real Keychain write; PyObjC remains an unverified, heavier new dependency. Neither is newly favored by this experiment's evidence — if anything, the ACL finding (§27.2) applies identically regardless of which language calls `SecItemAdd`, so switching languages would not avoid needing the "same identity" fix either way. |
| **4. A compiled native bridge (binary, not a script)** | **Not recommended**, unchanged from §26.5's own reasoning, now reinforced: a custom-compiled binary is ad-hoc signed on this machine (the same fragility already identified for the Python venv interpreter, §22-D4) — its ACL identity would itself be unstable across rebuilds, compounding rather than fixing the identity-consistency problem §27.2 just surfaced. |

**Recommendation for ScriptLiv's current Python/FastAPI architecture: Option 1** — a `KeychainKEKStore`
implementation that shells out to the *same* Swift script, via subprocess, for both `create()` and
`retrieve()`, each call with its own short, mandatory timeout. No dependency installed, no production
binary compiled, no change to `app/credentials.py`'s existing `KeychainKEKStore` protocol shape.

### 27.5 Security requirements, addressed directly

- **Keychain item access-control behavior:** confirmed by real experiment (§27.1) — default ACL trusts
  only the creator; a different reader is met with an authorization request rather than a clean denial.
- **Same executable identity required for read and write?** Not *strictly* required in principle (an
  explicit multi-trust ACL, constructed via `SecAccess`, could name several trusted identities at creation
  time) — but using the *same* identity for both is the simpler, lower-risk fix, and is what §27.4
  recommends. The explicit-multi-trust-ACL alternative is more complex to implement correctly and is not
  recommended as the primary approach, consistent with this document's own preference for the smallest
  reliable mechanism (§26.6's own framing, applied again here).
- **Do Swift scripts and `/usr/bin/security` have different authorization behavior?** **Yes, confirmed** —
  this is the single most important, newly-established fact in this investigation, directly contradicting
  an assumption the original design made (§27.2).
- **Preventing a GUI prompt from hanging a backend request:** two layers, not one — (a) an explicit, short
  timeout on every single Keychain-touching subprocess call, unconditionally, regardless of whether the
  identity-consistency fix is believed to prevent the prompt from ever being triggered (defense in depth —
  confirmed necessary by this experiment, not optional); (b) the identity-consistency fix itself (§27.2),
  which addresses the actual cause rather than only bounding its symptom.
- **Distinguishing `errSecItemNotFound`, access denied, locked, and other `OSStatus` codes:** GENERAL
  KNOWLEDGE, not independently re-verified live in this task beyond the already-confirmed
  `errSecItemNotFound` (exit 44, §21.3): `errSecAuthFailed` and `errSecInteractionNotAllowed` are the
  documented codes for authorization failure and "interaction required but not permitted" respectively.
  **Whether this specific hang should have produced a fast `errSecInteractionNotAllowed` instead of
  actually attempting a GUI prompt is not resolved by this task** — flagged as a real, open question for
  the next real-machine experiment (§27.7), not asserted either way.
- **Secret-exposure prevention (argv/logs/temp files/diagnostics):** unchanged from §25/§26 — stdin-based
  passing, no temp files, no raw key material in any log line. Unaffected by the ACL finding.
- **Verifying the actual stored accessibility attribute:** still only a design (`SecItemCopyMatching` +
  `kSecReturnAttributes`, §26.4) — **not yet confirmed by any real read**, since the prior experiment never
  reached this step. A core objective of the next experiment (§27.7).
- **"Do not assume a successful write proves a successful read"** — this is no longer just a caution; it
  is the exact, literal outcome the §26.7 experiment demonstrated. Restated here as a confirmed design
  principle, not a hypothetical one.

### 27.6 Proposed Keychain abstraction

No code is created by this section — proposed contracts only, refining (not replacing) `app/
credentials.py`'s existing `KeychainKEKStore` protocol:

- **`create_kek() -> bytes`** — generates a fresh 32-byte random key (`secrets.token_bytes`), stores it via
  the Swift helper's own creation mode (same identity used for `get_kek`, §27.2), with
  `kSecAttrAccessibleWhenUnlockedThisDeviceOnly` explicit, and returns the generated bytes. A short,
  mandatory subprocess timeout; never retried internally (D5, unchanged).
- **`get_kek() -> bytes`** — retrieves via the *same* Swift helper (never `/usr/bin/security`, per §27.2's
  fix). Raises `KEKNotFound` for the already-confirmed `errSecItemNotFound` signature; raises a **new,
  distinct** exception for a timeout/interaction-required outcome (proposed name: `KEKAuthorizationTimeout`
  or folded into the existing `KEKAccessError` with a distinguishing reason code — not decided here,
  flagged as an open implementation detail) rather than conflating a hang with an ordinary access error,
  since a timeout is a stronger operational signal (possible ACL misconfiguration) than a clean denial.
- **`get_or_create_kek() -> bytes`** — unchanged in its own race-tolerant logic (§25, already implemented
  and tested against a mock) — this function's own contract does not change; only the underlying
  `KeychainKEKStore` implementation it is given would, once a native/same-identity store exists.
- **`verify_kek_accessibility() -> str`** — new. Calls the Swift helper's "verify" mode, returns the raw
  `kSecAttrAccessible` value read back from the real item. Exists for diagnostic and test purposes (the
  authoritative check this document has been proposing since §26.4) — not part of the normal credential
  read/write path.

**Never silently regenerates an existing or inaccessible KEK** — unchanged, absolute, restated from every
prior section that has already established this (§21.1, §25).

### 27.7 Testing plan

**Deterministic, mocked — already satisfied by the existing `tests/test_credentials.py` suite (§25), no
new test needed for these:** exactly-once initialization, concurrent initialization, missing KEK, process
restart, secret-exposure prevention, compatibility with existing AES-256-GCM credential encryption (all
already covered against `_MockKeychainKEKStore`, unaffected by which real store implementation is
eventually wired in).

**Deterministic, mocked — new, once the proposed abstraction (§27.6) exists:** `verify_kek_accessibility()`
against a mock returning a fixed attribute string; a distinct authorization-timeout exception path,
separately from a clean `KEKNotFound`/`KEKAccessError`.

**Real-machine experiments, NOT performed in this task, each requiring its own separate authorization:**
1. Re-run creation AND retrieval **both** through the same Swift helper identity (not the CLI) — confirm
   the hang does not recur. This is the single most important unresolved question this investigation
   raises.
2. Confirm `verify_kek_accessibility()` actually reads back `kSecAttrAccessibleWhenUnlockedThisDeviceOnly`
   correctly for a real item — never reached in the prior experiment.
3. Deliberately attempt a cross-identity read (e.g. `/usr/bin/security` again) with a short timeout, to
   confirm the hang is reproducible and bounded, not a one-off — and to observe whether `errSecInteraction
   NotAllowed` is ever returned instead of a hang under any variation (§27.5's own open question).
4. Concurrent initialization against a real item (two real processes).
5. Locked-Keychain behavior specifically with the native path (distinct from the CLI path already
   partially characterized).

D9's own broader experiment set (§22: reboot, no-GUI-session, process restart against a real item) remains
unchanged and separately required — this section's five items are additive to it, not a replacement.

### 27.8 Unresolved owner decisions

1. Whether to proceed with experiment 1 above (the most direct test of this section's core hypothesis) —
   **PROPOSED, AWAITING OWNER APPROVAL**, not performed.
2. The exact exception design for a timeout/interaction-required outcome (§27.6) — a new, distinct
   exception vs. a reason code on the existing `KEKAccessError` — not decided.
3. Whether an explicit multi-trust ACL (naming more than one identity at creation time) is ever worth the
   added complexity, instead of strictly "same identity for everything" — not decided, not currently
   recommended.

## 28. P3.2.4 — unified native Swift Keychain implementation (2026-12-16)

**Authorized and implemented, this update.** Resolves §27.8 item 2 (the exception design) as part of
building it: a new, distinct `KEKAuthorizationTimeout` exception, never folded into `KEKAccessError`. No
real-Keychain experiment was performed — all testing is against mocked `subprocess.run`, per this task's
own explicit restriction; the real-machine experiments listed in §27.7/§22 remain entirely separate and
still unauthorized.

**Files added:** `app/keychain_helper.swift` — the one Swift script now used for every Keychain
operation (`create`/`retrieve`/`verify`), communicating with Python exclusively via argv (non-sensitive
identifiers only), stdin (the KEK, `create` only), and one line of JSON on stdout per outcome.

**Files modified:** `app/credentials.py` — `CLIKeychainKEKStore` removed entirely (superseded, not kept
alongside the new mechanism, to avoid any risk of the known-broken mixed-identity pattern being used
again); `SwiftKeychainKEKStore` added, implementing `retrieve()`/`create()`/`verify_accessibility()`, all
through the same helper invocation. `KeychainKEKStore` protocol extended with `verify_accessibility()`.
New `KEKAuthorizationTimeout` exception. `get_or_create_kek()` itself is **unchanged** — its existing,
already-tested race-tolerant logic composes with the new store exactly as it did with the old one, since
both satisfy the same protocol shape. `tests/test_credentials.py` — the three `CLIKeychainKEKStore`-based
tests removed (including the one that invoked the real Keychain CLI live, no longer appropriate now that
creation and retrieval are both handled by the new store and no live test is authorized this round); 14
net new tests added.

**Swift helper architecture:** a single dispatch on `args[1]` (`create`/`retrieve`/`verify`); every
non-success path calls `emitError(code, osstatus)`, mapping `errSecItemNotFound`/`errSecAuthFailed`/
`errSecInteractionNotAllowed`/`errSecDuplicateItem` to a small, fixed vocabulary (`not_found`/
`auth_failed`/`interaction_not_allowed`/`duplicate_item`/`unknown`) — the raw `OSStatus` integer is also
included for diagnostics, never any text that could echo back caller-supplied input. `verify`'s own query
requests `kSecReturnAttributes` only, never `kSecReturnData` — structurally incapable of fetching the
secret itself. Exit code is always `0` for any well-formed JSON response, success or error; the Python
side treats a non-zero exit, or stdout that fails to parse as the expected shape, as untrustworthy and
fails closed — never assumes success. **Validated by a pure syntax/type-check compile pass**
(`swiftc -typecheck app/keychain_helper.swift` — exit 0, confirmed both manually and via
`test_keychain_helper_swift_source_type_checks`) — this never executes the program or touches Keychain,
only confirms the Swift source is valid and the Security-framework symbols are referenced correctly.

**Accessibility enforcement:** `kSecAttrAccessibleWhenUnlockedThisDeviceOnly` (D2, approved) is set
unconditionally on every `create` call, in the query dictionary itself — never a parameter, never
conditional, never weakened to make a test pass (this task's own explicit instruction; no test in this
suite asserts anything about accessibility OTHER than confirming the Swift source correctly references
`kSecAttrAccessible`/`kSecAttrAccessibleWhenUnlockedThisDeviceOnly` by name).

**Python integration:** `SwiftKeychainKEKStore._run()` is the one method that ever invokes the helper —
`subprocess.run(["/usr/bin/swift", helper_path, operation, service, account], input=..., timeout=...)`.
Every call passes `KEK_SUBPROCESS_TIMEOUT_SECONDS` (5s) explicitly; `subprocess.run`'s own `timeout=`
mechanism is what the real experiment (§26.7) proved is actually necessary, not optional — a hang is a
confirmed, not theoretical, failure mode.

**Timeout and process-cleanup behavior:** a `subprocess.TimeoutExpired` is caught and re-raised as
`KEKAuthorizationTimeout` — logged (operation name and `reference()` only, never secret-bearing). Child-
process termination on timeout is `subprocess.run`'s own documented internal behavior (`Popen.communicate
(timeout=...)` → `TimeoutExpired` → `.kill()`); `test_subprocess_timeout_mechanism_actually_terminates_
the_child_process` proves this exact mechanism directly (via `/bin/sleep`, never Keychain/Swift) by
checking the process is genuinely gone (`os.kill(pid, 0)` raising `ProcessLookupError`) afterward.

**Error mapping, enforced and tested:** `not_found` → `KEKNotFound`; every other error code → `KEKAccess
Error` (carrying the code and raw `osstatus` in its own message, never secret-bearing); a subprocess
timeout → `KEKAuthorizationTimeout`, distinct from both; a non-zero exit, unparseable JSON, or a response
missing the expected fields → `KEKAccessError`, fail-closed, never assumed successful.

**Security and secret-exposure protections, verified by test, not just described:** the KEK never appears
in argv (`test_swift_store_create_never_passes_kek_via_argv`, mocked `subprocess.run`, inspects the exact
args list); no temp file anywhere in the module (`test_credentials_module_never_uses_a_temp_file`,
unchanged); no secret material in logs on any failure path (existing `caplog`-based tests, unaffected by
the store change, since they operate at the `get_or_create_kek`/credential level, not the store's own
internals).

**Test results:** focused — `pytest tests/test_credentials.py -q` → **47 passed** (was 36; -3 removed, +14
added = +11 net; includes 1 `swiftc`-based structural test that type-checks but never executes the helper).
Full regression — `pytest -q` → **958 passed, 4 skipped** (baseline before this task: 947 passed, 4
skipped — **+11 net, zero regressions, zero failures**).

**Git integrity:** branch `pre-asr-readiness` throughout; no staging, commit, push, reset, stash, clean, or
branch switch at any point. Baseline (88 status lines) compared after implementation: exactly **one** new
line — `app/keychain_helper.swift`, new and untracked. `app/credentials.py` and `tests/test_credentials.py`
remain on the untracked list exactly as before (already there pre-task, only their contents changed). No
Phase 1/2, Cashfree, Stripe, Canary, or Svarah file was opened. **No real Keychain item was created, read,
modified, or deleted at any point** (`security list-keychains -d user` confirmed unchanged before and
after — the single pre-existing login keychain). No `security dump-keychain` was run. No LaunchAgent/
LaunchDaemon was created. No authorization dialog was triggered.

**Remaining real-machine D9/§27.7 experiments, unchanged, none performed:** same-helper creation and
retrieval on the real Mac mini (the single most important remaining unknown — confirms or refutes this
section's own core hypothesis); real accessibility verification (`verify_accessibility()` against a real
item); cross-identity behavior with a bounded timeout (confirming the hang is reproducible and bounded);
concurrent initialization against a real item; locked-Keychain behavior on this native path; D9's own
broader reboot/no-GUI-session/process-restart-against-a-real-item set.

**Acceptance recommendation, unchanged:** P3.2.4 is implemented and tested for everything not requiring a
real Keychain, now with the root-cause fix (unified identity) in place rather than only diagnosed. It is
**NOT** marked owner-accepted — full acceptance remains blocked on the real-machine experiments above,
none of which this task performed or was authorized to perform.

## 29. P3.2.4 — `verify_accessibility` extraction fix and real-Keychain confirmation probe (2026-12-16)

**Authorized and performed, this update: one narrowly-scoped code fix, its automated tests, and one
isolated real-Keychain probe** (`com.snypar.scriptliv.test-accessibility-probe-v3` /
`test-probe-account-v3`, never the real `KEK_SERVICE`/`KEK_ACCOUNT`). D9's broader experiment set remains
untouched and separately required.

### 29.1 The fix

`app/keychain_helper.swift`'s `verify` case previously did `(attrs[kSecAttrAccessible as String] as?
String) ?? "unknown"` — a silent fallback that reported a FABRICATED "success" whenever the cast failed,
for any reason. Replaced with explicit, three-outcome handling, none of them silent: (1) the attribute key
is entirely absent → `{"status":"error","code":"accessibility_attribute_missing","available_keys":[...]}`;
(2) present but not a recognized string-like type (`String` or `CFString`, tried in order) →
`{"status":"error","code":"accessibility_attribute_unexpected_type","actual_type":...,
"actual_description":...}`; (3) a recognized string value → the real, genuine value, returned as `"ok"`.
**`"unknown"` can never again be emitted as a successful result** — enforced both by the new code path and
by a dedicated source-level regression test (§29.2). `app/credentials.py::_raise_for_error` was extended
to surface these new diagnostic fields in its exception message (attribute *names*/*types* only, never any
value tied to the credential — `verify`'s own query still never requests `kSecReturnData`).

### 29.2 Tests added

`available_keys` not matching, non-string `accessible` value, the new `accessibility_attribute_missing`
and `accessibility_attribute_unexpected_type` error codes (each asserted to surface their diagnostic
detail in the raised exception's own message), and a source-level regression guard
(`test_keychain_helper_source_never_fabricates_unknown_as_a_successful_verify_result`-style check)
asserting the literal `?? "unknown"` pattern can never reappear in the real helper source. Focused:
`pytest tests/test_credentials.py -q` → **52 passed** (was 47, +5). Full regression: `pytest -q` → **963
passed, 4 skipped** (was 958/4 — +5 net, zero regressions, zero failures).

### 29.3 The real-Keychain probe — result

| Step | Result |
|---|---|
| Warm-up verify (nonexistent item) | `KEKNotFound`, fast, no hang |
| `create()` | Succeeded, 0.22s |
| `retrieve()` — same identity | **Succeeded, 0.21s, round-trip byte-exact — no hang, no `SecurityAgent`** (re-confirms §28's own fix, independently, a second time) |
| `verify_accessibility()` — same identity, the fix under test | **Correctly failed closed**: `KEKAccessError`, code `accessibility_attribute_missing`, `available_keys: ['acct', 'cdat', 'class', 'labl', 'mdat', 'svce']` |
| Cleanup (`delete`, exact test item only) + confirm gone | Succeeded; confirmed `KEKNotFound` afterward |

**The fix itself is proven correct:** the helper no longer reports a fabricated "unknown" success — it
failed closed, with a precise, genuinely diagnostic error, exactly as designed.

### 29.4 A more significant finding than the original casting-bug hypothesis

The returned `available_keys` **do not include `pdmn`** (the raw internal key `kSecAttrAccessible`
resolves to) at all — only `acct`/`cdat`/`class`/`labl`/`mdat`/`svce` (account, creation date, item
class, label, modification date, service). **This was not a Swift type-casting bug.** The attribute is
genuinely absent from what `SecItemCopyMatching` returns for this item via `kSecReturnAttributes` on this
machine's keychain.

**A plausible explanation, GENERAL KNOWLEDGE, NOT confirmed by any further test this task performed:**
macOS has historically supported two distinct Keychain storage models — the legacy, file-based keychain
(`~/Library/Keychains/login.keychain-db`, what `security`/plain `SecItemAdd` targets by default) and the
newer "Data Protection Keychain" (opted into via `kSecUseDataProtectionKeychain: true`). `kSecAttrAccessible`
is understood to be most meaningfully tracked and enforced in the Data Protection Keychain model; on the
legacy file-based keychain, it is plausible the attribute is accepted as a creation-time hint without
error but is not subsequently exposed as a separately queryable attribute, and — more importantly for D2 —
**may not be meaningfully enforced in the same device-lock-state sense the approved design assumes.**

**This reframes the central open question for D2.** It is no longer just "can we read back the
accessibility value" — it is **"does `kSecAttrAccessibleWhenUnlockedThisDeviceOnly`, set via plain
`SecItemAdd` against the legacy file-based keychain, have any real enforcement effect at all on this
machine, or does it need `kSecUseDataProtectionKeychain: true` (or an equivalent opt-in) in BOTH the
create and verify/retrieve queries to be meaningfully tracked and enforced?** This is a real, unresolved,
higher-stakes question than the casting bug this task was asked to fix — flagged prominently, not buried,
and **not investigated further in this task**, since doing so would mean another real-Keychain write
beyond the one probe explicitly authorized.

### 29.5 Recommendation for the next step, not performed here

Investigate whether adding `kSecUseDataProtectionKeychain: true` to the helper's `create`/`retrieve`/
`verify` queries changes the returned attribute set to include `kSecAttrAccessible` — and, separately,
whether doing so changes anything about the unattended-access/ACL behavior §26-§28 already characterized
(`kSecUseDataProtectionKeychain` could plausibly interact with cross-process trust differently than the
legacy keychain does). **Requires its own explicit authorization and its own isolated real-Keychain
probe** — not assumed, not performed by this task.

**Follow-up performed in §30**: this was investigated, probed on a real machine, and resolved to a
specific, documented outcome (not "impossible," not "satisfied either") — see §30.1 for the precise
conclusion and §30.7 for the probe record.

### 29.6 Repository integrity

Branch `pre-asr-readiness` throughout; no staging, commit, push, reset, stash, clean, or branch switch.
Git status compared against baseline: **zero new lines** — `app/credentials.py`, `app/keychain_helper.swift`,
and `tests/test_credentials.py` were all already untracked/modified before this task; only their contents
changed. **No real Keychain item survives this task** — the one test item created was deleted and its
absence confirmed (`KEKNotFound`) before this task ended; `security list-keychains -d user` shows the same
single, pre-existing login keychain before and after; no `SecurityAgent` process appeared at any point (`ps
aux`, checked explicitly, both after the probe's own steps and at task end). No `security dump-keychain`
was run. No reboot/logout/D9 experiment was performed. No dependency installed. No Phase 1/2, Cashfree,
Stripe, Canary, or Svarah file was opened.

**Acceptance recommendation, updated:** the `verify_accessibility` fix itself is correct and proven. **The
underlying question of whether D2's accessibility class is actually enforced on this machine's keychain
model remains open — now more precisely characterized, not resolved.** P3.2.4 is **NOT** marked
owner-accepted; §29.5's own follow-up investigation is an explicit prerequisite this document did not
previously know to ask for, in addition to D9's unchanged broader experiment set.

## 30. P3.2.4-D10 — Keychain Data Protection and Code-Signing Strategy (investigated 2026-12-15, updated 2026-12-15)

### 30.1 Investigation conclusion

**Data Protection Keychain investigation completed; current helper invocation is incompatible with the
required entitlement; legacy Keychain remains operational; accessibility enforcement remains
unverified.**

§29.5 hypothesized that the missing `kSecAttrAccessible` attribute (found in probe-v3) might be explained
by the helper defaulting to macOS's legacy file-based keychain, and that `kSecUseDataProtectionKeychain:
true` might be the fix. **This hypothesis is CONFIRMED correct as a diagnosis**: the legacy keychain does
not track the attribute. **The fix itself is CONFIRMED currently UNUSABLE from this helper's invocation
mechanism** — proven by a second real probe, not assumed. This does **not** mean accessibility enforcement
is impossible on this platform — only that this specific helper, invoked this specific way, cannot use it
today. It also does **not** mean the current legacy-keychain implementation satisfies the approved D2
accessibility requirement — it means that requirement's enforcement remains undemonstrated, a standing gap
this section narrows but does not close.

### 30.2 Apple documentation evidence

- **TN3137 "On Mac keychain APIs and implementations"** (developer.apple.com/documentation/technotes/tn3137):
  macOS has two keychain implementations — the legacy file-based keychain and the data protection keychain
  (which originated on iOS, came to macOS with iCloud Keychain in 10.9). The `SecItem` API defaults to the
  legacy keychain on macOS. Apple's own guidance: set `kSecUseDataProtectionKeychain: true` in every macOS
  keychain query to target the modern keychain, specifically "when adding, searching for, or deleting an
  item to which the `kSecAttrAccessible` or `kSecAttrSynchronizable` attributes apply."
  (Full TN3137 body could not be rendered via automated fetch — Apple's doc site is JS-rendered; the above
  is the search index's own summary of the page, corroborated independently below. Not a verbatim quote.)
- **developer.apple.com/documentation/security/ksecusedataprotectionkeychain**: constant reference page
  (body also not renderable via automated fetch; existence and name confirmed).
- **Availability**: `kSecUseDataProtectionKeychain` is available macOS 10.15 (Catalina) and later. This
  machine runs macOS 26.7.1 — far above the minimum, no version compatibility concern.
- **Corroborating real-world evidence** (GitHub issue, CupThreadSwiftSDK #552): describes the exact same
  symptom class observed in probe-v3 — setting `kSecAttrAccessible` without
  `kSecUseDataProtectionKeychain` either errors, or (the "tolerated" case matching this project's own
  probe-v3 result) the item lands in the legacy keychain with the documented accessibility guarantee
  **unenforced**, not tracked as queryable metadata. This matches probe-v3's finding precisely:
  `SecItemAdd` returned `errSecSuccess` (no error), but `pdmn` (`kSecAttrAccessible`) was absent from
  `available_keys` on verify.
- **Consistency requirement**: multiple independent sources (Apple developer forums, community guidance)
  confirm the flag must be set on **every** `SecItem*` call — add, copy-matching, delete — never some
  calls and not others; an item added under one backend is invisible to a query against the other
  (different underlying stores, not a mode switch on the same store).
- **The new, blocking finding — `errSecMissingEntitlement` (-34018)**: confirmed via Apple developer
  forums (developer.apple.com/forums/thread/4743) and independent guidance: *"A binary with no
  entitlements has no keychain access group, so DP-keychain `SecItemAdd` fails with -34018 ... an unsigned
  binary (the common case for a CLI tool, daemon, or library) can't use it [the data protection keychain]
  at all without code-signing setup,"* and *"If you're using the traditional file-based keychain, you
  should never see error -34018."* This is a **data-protection-keychain-only** failure mode.

### 30.3 Technical explanation

The previous configuration (no `kSecUseDataProtectionKeychain`) did not expose `kSecAttrAccessible`
because `SecItemAdd`/`SecItemCopyMatching` defaulted to the legacy file-based keychain, which accepts
`kSecAttrAccessible` as an input without error but does not track or enforce it as queryable metadata —
exactly probe-v3's result. Routing to the data protection keychain is the Apple-documented fix for that
specific gap. **However**, the data protection keychain requires the calling process to hold a real
keychain-access-groups entitlement (from proper code signing / provisioning). `app/keychain_helper.swift`
is invoked as `/usr/bin/swift <script>.swift` — a bare, ad-hoc-signed script interpretation, not a
provisioned, entitled binary — so it has no such entitlement. The fix for one gap (unenforced
accessibility) directly collides with an unrelated prerequisite (code-signing/entitlements) that this
project's helper does not currently meet.

### 30.4 Files changed

- **`scriptliv_api/app/keychain_helper.swift`**: refactored `create`/`retrieve`/`verify` to build their
  query dictionaries from one shared `baseQuery(service:account:)` function (consistency-by-construction,
  no behavior change — `kSecClass`/`kSecAttrService`/`kSecAttrAccount` only). `kSecUseDataProtectionKeychain`
  was added, probed, found to break real `create()` with `errSecMissingEntitlement`, and **removed again**
  — the file does not use it. A comment block documents the full investigation and the reason it is
  deliberately absent, so this is not re-attempted blindly in a future task.
- **`scriptliv_api/app/credentials.py`**: added `EXPECTED_KEK_ACCESSIBILITY` and
  `verify_kek_accessibility_matches_expected(store)` — a policy check, independent of the keychain-backend
  question, that raises `KEKAccessError` if the real, reported accessibility value is not exactly the
  approved D2 value. Updated the module's D4 docstring with the full SS30 investigation record.
- **`scriptliv_api/tests/test_credentials.py`**: added 7 tests (net), covering the `baseQuery` consistency
  refactor, a source-level guard that `kSecUseDataProtectionKeychain` stays absent (so it cannot silently
  reappear without this record being revisited), the new expected-value policy check (accept/reject/
  propagate-failure), and a timeout/no-retry test against the new function.

### 30.5 Implementation details

No change to the production Keychain backend selection (still the legacy file-based keychain, same as
probe-v2/v3's already-proven-working configuration — the revert restores this exact, previously-confirmed
query shape, not an untested guess). The only net production change is the `baseQuery` structural
refactor (zero behavior difference) and the new, independent `verify_kek_accessibility_matches_expected`
Python-side policy function.

### 30.6 Automated tests

Focused: `pytest tests/test_credentials.py` — **59 passed** (52 pre-existing + 7 new), 0 failed, 0 skipped.
Full suite: `pytest` (scriptliv_api) — **970 passed, 4 skipped** (963 pre-existing + 7 new), 0 failed —
zero regressions. `swiftc -typecheck app/keychain_helper.swift` passes.

### 30.7 Real-machine probe (`test-accessibility-probe-v4`)

Service/account: `com.snypar.scriptliv.test-accessibility-probe-v4` / `test-probe-account-v4` (disposable,
never `KEK_SERVICE`/`KEK_ACCOUNT`). Helper: a scratch copy of the then-current (DPK-enabled) helper plus a
`delete` case, in `/tmp`, deleted at the end of this task.

| Step | Result | Time | OSStatus |
|---|---|---|---|
| 0. pre-existence check | absent (`KEKNotFound`), as required before proceeding | 0.41s | — |
| 1. create (with `kSecUseDataProtectionKeychain: true`) | **failed**: `KEKAccessError`, code `unknown` | fast, no hang | **-34018 (`errSecMissingEntitlement`)** |
| 2–3. retrieve / verify | not reached — create must succeed first | — | — |
| cleanup check | confirmed no item exists (`SecItemAdd` never persisted anything) | — | — |

No `SecurityAgent` process appeared at any point (checked via `ps aux` immediately after). This was a
**clean, fast, well-defined error**, not a hang — no retry was attempted, per instruction. No second probe
item was created. The scratch helper and driver script were deleted from `/tmp` after use.

### 30.8 Security assessment

**The approved D2 accessibility requirement (`kSecAttrAccessibleWhenUnlockedThisDeviceOnly`) has still NOT
been demonstrated as actually enforced on this machine's keychain.** This task narrowed the explanation
(legacy keychain does not track the attribute) and identified the Apple-documented fix
(`kSecUseDataProtectionKeychain`), but also proved that fix is not usable without a separate, unauthorized
architecture change (code-signing/entitlements for the helper). The production code was left in its
previously-working state (create/retrieve succeed; accessibility enforcement unverified) rather than a
newly-broken one. No weakening of the accessibility requirement was made to obtain a passing result, as
instructed — the opposite: a passing-but-false-sense-of-security path was explicitly not taken.

### 30.9 Git status

Before: branch `pre-asr-readiness`; `app/credentials.py`, `app/keychain_helper.swift`,
`tests/test_credentials.py` already modified/untracked (per §29.6's own baseline). After: **identical set
of paths modified, no new untracked files, no git operation of any kind performed** (confirmed via
`git status --porcelain=v1` diffed against the pre-task snapshot — zero difference in the file list). All
scratch files (`/tmp/p324_experiment_helper4.swift`, `/tmp/p324_run_experiment4.py`) were created outside
the repository and deleted before this task ended.

### 30.10 Execution-context constraint (read-only follow-up investigation, 2026-12-15)

A second, read-only investigation (no code, signing, or Keychain changes) established an additional,
platform-level constraint independent of signing: **per TN3137, the Data Protection Keychain is available
only to processes running in a user context; it is not available to a `launchd` daemon running in the
system context (a `LaunchDaemon`).** A daemon running outside the user's context must target the
file-based (legacy) keychain regardless of signing or entitlements. (This is a consistent finding across
several independent search-indexed sources attributing it to TN3137 and to direct Apple-forum reports of
the same restriction; TN3137's own body text could not be fetched verbatim — Apple's documentation site
is JavaScript-rendered — so this is recorded as corroborated-but-not-verbatim-quoted, not an invented
quotation.)

This means **a signed helper with the correct entitlement does not, by itself, resolve the execution-
context question** — it only resolves the signing/entitlement question. Both must be satisfied together:
- **User context** (an interactively-logged-in session, or a user-level `LaunchAgent`): the Data
  Protection Keychain is reachable in principle, subject to the signing/entitlement requirements below.
- **System context** (a `LaunchDaemon`): the Data Protection Keychain is **not** reachable at all; only
  the file-based keychain (including the System keychain) is available, independent of any signing work.

**Open architecture question, not resolved by this document:** this repository currently has no
`launchd` configuration of any kind (`.plist`, `LaunchAgent`, or `LaunchDaemon`) for `scriptliv_api` —
`run_staging.py` starts `uvicorn` directly, with no evidence establishing whether the eventual production
deployment on the Mac mini will run in a user context (LaunchAgent / manually-started session) or a
system context (LaunchDaemon). **This must be decided before any Data-Protection-Keychain work is
authorized**, since the answer determines whether that path is even available at all, separent of signing.

### 30.11 Architecture alternatives (updated)

**Option A — Standalone compiled and signed Swift helper.**
Requires a suitable signing identity (Team ID) and a `keychain-access-groups` entitlement authorized by a
provisioning profile; requires a stable signing/entitlement lifecycle (identity rotation or loss orphans
existing Keychain items, forcing KEK rotation); must be evaluated against the open execution-context
question in §30.10 — a signed helper run as a `LaunchDaemon` still cannot reach the Data Protection
Keychain. **Not recommended using the current personal free Apple Development identity** found on this
machine (`Apple Development: originalsadk@gmail.com`, unrelated to Snypar Technologies) — free-team
provisioning profiles are reported (search-indexed Apple-forum/community sources, not independently
verified against Apple's own verbatim documentation) to expire on the order of days, which is
operationally unworkable for an unattended local service without an automated weekly re-signing process
that does not currently exist and was not evaluated here.

**Option B — Signed application bundle containing the helper.**
Potentially provides a more structured signing/entitlement arrangement (bundle-level `Info.plist` and
entitlements rather than a bare script or binary), but adds packaging/build complexity. No established
advantage over Option A for the current single-host, non-distributed deployment. Must satisfy the same
§30.10 execution-context constraint and the same signing-identity requirements as Option A.

**Option C — Retain the current legacy Keychain architecture.**
Keep the operational implementation exactly as it is (create/retrieve succeed; `kSecAttrAccessible` is
requested at creation but not independently verifiable via query). Explicitly document the unverified
accessibility guarantee as a named, accepted residual risk for the current deployment, rather than
pursuing Options A or B. Revisit if the threat model, deployment target (user vs. system context), or
owner risk tolerance changes. Secure-Enclave-backed asymmetric key storage is noted as a structurally
different alternative mechanism, **not evaluated in any depth and not a validated solution** — a
candidate for a separate, future, dedicated investigation only.

### 30.12 D10 decision: **OWNER APPROVED — Option C(i), local pilot only (2026-12-15)**

**P3.2.4-D10 Option C(i): Retain the Existing Legacy Keychain Architecture for the Local Pilot — OWNER
APPROVED, 2026-12-15.**

**Scope.** This approval is limited to the current single-host, physically-controlled Mac mini local
pilot deployment. It is not a general or production approval and does not extend automatically to any
other deployment context.

**Accepted residual risk (recorded exactly as approved):**
- The legacy Keychain implementation is operational.
- `kSecAttrAccessibleWhenUnlockedThisDeviceOnly` is requested during credential creation.
- The accessibility attribute is not independently observable or verifiable through the current
  implementation.
- Successful credential creation and retrieval do not prove accessibility enforcement.
- The approved accessibility guarantee therefore remains unverified.

**This is an explicit, scoped residual-risk acceptance. It is NOT a claim that the original D2
accessibility requirement has been technically satisfied.** §30.1–30.11's technical investigation and
probe history (probe-v3, probe-v4, the execution-context finding) stand unchanged as the factual record
behind this decision. The rejected/unselected alternatives and their rationale are preserved as recorded:
**Option A (standalone signed helper)** and **Option B (signed application bundle)** — both requiring the
Data-Protection-Keychain entitlement and signing infrastructure described in §30.2–30.3 and §30.11 — are
**deferred**, not rejected outright; either may be reconsidered under a future architecture decision.
**Secure-Enclave-backed asymmetric key storage remains unevaluated** and is explicitly **not part of this
approval**.

**Mandatory review conditions.** This decision must be revisited — via a new architecture decision, not an
automatic adoption of Option A/B — before any of the following:
- Production deployment (beyond the current local pilot).
- Multi-user or multi-tenant hosting.
- Moving the service to a different execution context (e.g., from the undetermined user-context/
  `LaunchDaemon` status recorded in §30.10 to a confirmed system-context daemon, or vice versa).
- Changing the credential-storage architecture.
- Any deployment where the current physical-control assumptions (single host, physically controlled Mac
  mini) no longer hold.

Reconsideration under any of these conditions does not pre-determine Option A, B, or any specific
outcome — it requires its own, separate, explicit owner decision.

**Relationship to D2.** D2 (`kSecAttrAccessibleWhenUnlockedThisDeviceOnly`, OWNER APPROVED per §22/§23) is
not rewritten, superseded, or weakened by this decision. D2 remains the original approved technical
requirement. D10 Option C(i) is a separate, explicitly approved, **local-pilot residual-risk exception**
to the standing gap between that requirement and what the current implementation can demonstrate.
Accessibility enforcement remains **UNVERIFIED**. **This exception does not establish production
readiness** and does not, by itself, advance D9 or P3.2.4 acceptance.

### 30.13 D9 acceptance criteria — unchanged, restated for clarity

- A successful Keychain create/retrieve round trip (as already demonstrated in probe-v2/v3) **does not**
  prove D2 accessibility enforcement — these are separate claims, and this document does not conflate them.
- The legacy implementation's actually-observed behavior (accepts the accessibility value at creation,
  does not return it on query) is recorded accurately above, in §29.4 and §30.1–30.3 — not minimized, not
  overstated.
- No D9 experiment is to be marked as satisfying the accessibility requirement merely because a Keychain
  round trip succeeds.
- Any future change to the Keychain architecture (Option A, B, or a Secure-Enclave alternative) requires
  its own explicit owner authorization and its own isolated real-machine verification before any
  production use — consistent with every prior probe in this document.
- The full D9 real-machine experiment matrix (reboot, logout, locked-session, unattended LaunchAgent,
  concurrent initialization against a real item) remains **entirely unperformed**.

### 30.14 Milestone status

| Item | Status |
|---|---|
| P3.2.1 | Owner accepted |
| P3.2.2 | Owner accepted |
| P3.2.3 | Owner accepted |
| D10 | OWNER APPROVED — Option C(i), local pilot only (2026-12-15) |
| D9 | Pending |
| P3.2.4 | NOT OWNER-ACCEPTED |
| P3.2.5 | NOT AUTHORIZED |
| P3.2.6 | NOT STARTED |

**D10 approval does not complete D9 and does not automatically accept P3.2.4.** D9's full real-machine
experiment matrix (§30.13) remains entirely unperformed; P3.2.4 acceptance requires D9 completion plus
owner review of the resulting evidence, neither of which this decision touches.

**D10 is OWNER APPROVED for Option C(i), local pilot only (2026-12-15).** P3.2.4 remains
**NOT OWNER-ACCEPTED**. P3.2.5 remains **unauthorized**.

*(Dated 2026-12-15 historical record, preserved as written. P3.2.4 has since been accepted — see §35 —
within the same local-pilot scope this section already describes.)*

## 31. D9 execution-plan corrections (2026-12-15)

This section corrects three errors in the D9 execution *planning* layer (not the D9 acceptance criteria
themselves). **The original 8-row experiment table in §(P3.2.4-D9) above is unchanged — same experiment
IDs, same pass/fail conditions, same 8 objectives.** This section only corrects how that table was
sequenced, authorized, and described; it does not authorize any experiment, does not touch D2 or D10, and
does not perform any Keychain or Git operation.

### 31.1 Correction 1 — Row 1 / Row 2 dependency

**Error:** an earlier execution-planning note placed Row 2 before Row 1 in a recommended order, while
also describing Row 1's cleanup as deleting the item Row 2 depends on — a direct contradiction, and
inconsistent with the original table's own wording ("With the item from #1 present, call retrieval again,
in a fresh process").

**Correction:** Row 1 and Row 2 are a single connected execution unit, run in that order, sharing one
disposable fixture and one cleanup step:
1. Row 1 creates the disposable item and confirms its own pass condition (exactly one item, identical
   bytes across the two creation-adjacent calls). **The item is deliberately NOT deleted yet.**
2. Row 2 immediately follows, in a fresh process, retrieving that same still-present item and confirming
   its own pass condition (same bytes, no new item, no prompt).
3. Only after Row 2 completes does cleanup run once: delete the one disposable item, confirm its absence
   (`KEKNotFound`).

No second, independent disposable fixture is created for Row 2 — one fixture, created once, used by both
rows, deleted once. This matches the original table's own dependency ("item from #1") rather than
introducing a new fixture-management mechanism.

### 31.2 Correction 2 — Row 2 authorization

**Error:** the earlier execution-planning note classified Row 2 as **Category A ("already authorized")**
on the reasoning that its retrieval operation is the same shape as previously-run, already-authorized
probes (probe-v2/v3). This was incorrect once Row 1/Row 2 are correctly treated as one dependent unit
(§31.1): Row 2 has no independent existence apart from Row 1's creation and the pair's shared deletion.

**Correction — decomposed by actual operation:**
- **Retrieval of an already-existing disposable item** (Row 2's own action): the same *shape* of
  operation already performed under prior authorization (probe-v2/v3) — read-only, no Keychain state
  change by itself.
- **Creation/setup of that item** (Row 1's action, a prerequisite for Row 2 to have anything to
  retrieve): a real Keychain write — **not** covered by any existing authorization; requires separate
  owner approval.
- **Cleanup/deletion of that item** (the pair's shared final step): a real Keychain delete — **not**
  covered by any existing authorization; requires separate owner approval.

**No suitable disposable item currently exists** in the Keychain independent of this plan — every prior
probe item was deleted and its absence confirmed before that task ended (§29.6, §30.7, §30.9). There is
no pre-existing fixture Row 2 could retrieve against without Row 1 (or an equivalent, separately
authorized creation step) running first.

**Net reclassification: the combined Row 1+2 unit is Category B in its entirety.** Row 2 is never, on its
own, Category A — a workflow that depends on an unauthorized creation and ends in an unauthorized
deletion cannot be classified by the authorization status of its middle step alone. This corrects and
supersedes the prior report's Category A classification of Row 2.

### 31.3 Correction 3 — LaunchAgent / LaunchDaemon execution-context accuracy

**Error:** the earlier execution-planning note described Row 6 as rebooting the machine and explicitly
"do NOT log in interactively," while still expecting a LaunchAgent to run and attempt retrieval. This is
not physically coherent: a `LaunchAgent` runs inside a specific user's per-session `launchd` domain, which
does not exist, and is never started, until that user logs in (consistent with this document's own
earlier, correct finding in §21.3/§23.1.1). A LaunchAgent cannot execute before any login has occurred.

**The four distinct scenarios, named precisely:**
1. **Reboot, then interactive user login, LaunchAgent executes** — login starts the user's `launchd`
   session and the LaunchAgent within it; the LaunchAgent (not the interactive Terminal/GUI session)
   performs the retrieval attempt. **This is what Row 6 actually tests.**
2. **Reboot, with no user login at all** — no per-user `launchd` session is ever started, so no
   LaunchAgent exists to attempt anything. This scenario cannot produce evidence via a LaunchAgent, by
   definition. It is **not** one of the 8 D9 rows and is **not added here**.
3. **Full user logout, machine still running** — the existing "No active GUI session (distinct from #6)"
   row. Here the LaunchAgent was already running (started at an earlier login) *before* logout; the test
   is whether that already-running process retains Keychain access after the session logs out, not
   whether a LaunchAgent can start without a login.
4. **System-context `LaunchDaemon`** — a materially different execution context (root, pre-login, no
   user login keychain available at all without separate system-keychain work). **Not one of the 8 D9
   rows, not required by them, and not added by this section** — consistent with §22-D3's own existing
   rejection of LaunchDaemon as the deployment model and with the instruction not to introduce one
   without an explicit D9 requirement, which does not exist.

**What each of the 8 rows actually validates, and what it cannot establish:**

| # | Validates | Cannot establish |
|---|---|---|
| 1 | Create-path race/idempotency | Accessibility enforcement (mechanical claim only) |
| 2 | Retrieval stability, no duplicate creation | Accessibility enforcement (mechanical claim only) |
| 6 | Whether a LaunchAgent, freshly started by a post-reboot login, can retrieve a `WhenUnlockedThisDeviceOnly` item in that same session | Scenario 2 (no-login-at-all) — not reachable by any LaunchAgent; not tested by this row |
| "No active GUI session" | Whether an *already-running* LaunchAgent process retains access after the user fully logs out | Behavior at a boot where no login has ever occurred (that is row 6's and scenario 2's territory, not this row's) |
| "Process restart" | Absence of hidden in-memory caching across a real process restart | Anything about session/login state — restart happens within one unchanged session |
| 7 | Explicit-lock override behavior | Whether the item is reachable via any path other than the one tested; not a general ACL audit |
| 8 | The documented fail-closed `needs_reauth` signature on real deletion | Whether a *different* failure mode (corruption, wrong-item-returned) is also handled — out of this row's scope |
| 9 | Ciphertext/nonce stability across KEK rotation | Anything about accessibility or session state — rotation is orthogonal to D2 |

**D10 Option C(i) and its accepted residual-risk boundary are unchanged by this section.** None of rows
6, "no active GUI session," or 7 — even run exactly as corrected above — produce independent verification
of the `kSecAttrAccessible` attribute itself (still unobservable, §30.1–30.3); at most they produce
behavioral evidence consistent or inconsistent with the approved class, exactly as already stated in the
prior D9 readiness report. **Accessibility enforcement remains UNVERIFIED regardless of these
corrections.**

### 31.4 What remains unchanged

All 8 original experiment IDs, objectives, and pass/fail criteria (§(P3.2.4-D9) table) — untouched. D2 —
untouched. D10 — untouched, still OWNER APPROVED for Option C(i), local pilot only. No experiment is
authorized by this section. No Keychain or Git operation was performed to produce it.

## 32. D9 temporary deferral and P3.2.5 preparation (2026-12-15)

### 32.1 D9 — TEMPORARILY DEFERRED (physical Mac mini access unavailable)

| # | Experiment | Result |
|---|---|---|
| 1 | Initial KEK creation exactly once | **PASS** (evidence: this document, prior dated entry) |
| 2 | Existing KEK retrieval | **PASS** |
| 9 | KEK rotation / DEK re-wrap | **PASS** |
| 8 | Missing KEK → `needs_reauth` | **PASS** |
| — | Process restart (isolated disposable backend, PID 72930 untouched) | **PASS** |
| 7 | Locked Keychain | **DEFERRED** |
| — | No active GUI session | **DEFERRED** |
| 6 | Reboot / LaunchAgent | **DEFERRED** |

**5 of 8 experiments PASS; their existing evidence, elsewhere in this document, is preserved unchanged —
nothing above is re-derived or re-stated as new.** The 3 deferred rows are deferred, **not waived**: their
original objectives and pass/fail criteria (§(P3.2.4-D9) table, §31.3's per-row validates/cannot-establish
table) remain exactly as written and exactly as binding as before this entry. **D10 Option C(i) remains
OWNER APPROVED, 2026-12-15, unchanged in scope or wording. Accessibility enforcement
(`kSecAttrAccessibleWhenUnlockedThisDeviceOnly`) remains UNVERIFIED.** This deferral is not an acceptance
exception and does not waive any requirement. **P3.2.4 remains NOT OWNER-ACCEPTED.**

*(Dated 2026-12-15 historical record, preserved as written. Accessibility enforcement remains UNVERIFIED
exactly as stated — nothing here changes. P3.2.4 has since been accepted within the local-pilot scope —
see §35 — via an explicit owner decision to accept this exact residual risk, not a claim that it was
later verified.)*

### 32.2 P3.2.4 acceptance criterion 14 — explicitly held UNRESOLVED

Criterion 14 (§15): *"The chosen local KEK-storage mechanism is confirmed appropriate for the actual pilot
machine's OS before P3.2.4 is considered complete — not assumed from this dev environment's own OS."*
**Status: UNRESOLVED, pending both of:**
1. The remaining D9 evidence (rows 6, 7, "no active GUI session") — not available while physical access to
   the Mac mini is unavailable.
2. **An explicit owner decision**, not made here and not inferred here, on whether D10's owner-approved
   residual-risk acceptance (§30.12) satisfies criterion 14 within D10's own approved local-pilot scope,
   or whether criterion 14's literal text still requires the 3 deferred rows regardless of D10.

No historical evidence, no prior owner decision (D2, D10, or any §15 criterion's original wording), and no
other criterion's status is changed by this section.

**Update 2026-12-28 — the owner decision named in point 2 above has now been made.** Status changes to:
**RESOLVED FOR APPROVED LOCAL-PILOT SCOPE — OWNER-ACCEPTED RESIDUAL RISK.** The owner selected Option A:
D10's existing residual-risk acceptance (§30.12) satisfies Criterion 14, within D10's own approved
local-pilot scope only. Full decision record, rationale, scope, and mandatory reassessment triggers:
`docs/phase3_workflow_integrations/P3_2_4_D10_CRITERION_14_OWNER_DECISION_RECORD.md` §6–§7.

This update does **not** retroactively change point 1 above — D9 rows 6/7/"no active GUI session" remain
**DEFERRED**, not executed, not scored as PASS; the decision makes them *not required to close Criterion
14 within the approved local-pilot scope*, which is distinct from marking them passed or verified. Outside
that scope, or on any of D10 §30.12's own reassessment triggers, Criterion 14 reverts to UNRESOLVED. The
original Criterion 14 wording in §15, D10's own historical record in §30.12, and every D9 result in §32.1
are unchanged by this update. **Criterion 15 remains independently UNRESOLVED** — no real OAuth provider
sandbox demonstration has occurred; this update does not touch it. This update does **not** accept P3.2.4
as a whole, does not establish production readiness, and does not authorize OAuth Stage 2 or P3.2.6.

### 32.3 P3.2.5 — design and isolated test preparation

**New file, not wired into the running application:** `scriptliv_api/app/oauth_lifecycle.py`. Defines no
FastAPI route and is not imported by `app/main.py` (confirmed: `grep oauth_lifecycle app/main.py` returns
nothing) — structurally unreachable via any live HTTP path, not merely unregistered by convention. Contents:
`state` generation (`secrets.token_urlsafe`) and validation (`PendingOAuthState`/`validate_oauth_state`,
rejecting mismatch, expiry, and replay via a one-shot `used` flag); PKCE pair generation and verifier→
challenge confirmation (RFC 7636 S256); a `CredentialLifecycleStatus` state machine
(`pending_authorization`→`active`⇄`needs_reauth`→`revoked`, `revoked` terminal, illegal transitions raise);
an `OAuthAuditEvent` shape carrying ids/status/reason only, never token material; a pure `needs_refresh`
predicate (D5-equivalent bounded-refresh check, no scheduler/retry loop implemented); and Pydantic
request/response contracts for connect/callback/revoke (`OAuthConnectRequest/Response`,
`OAuthCallbackRequest/Result`, `OAuthRevokeRequest/Result`) — typed shapes only, no route decorators, no
`APIRouter`.

**New test file:** `scriptliv_api/tests/test_oauth_lifecycle.py`, 18 tests, all passing — state
uniqueness/validation (accept/forged/expired/replay), PKCE round-trip and randomness, all legal lifecycle
transitions, the terminal `revoked` state, rejection of an illegal transition, `needs_refresh`'s three
boundary cases, audit-event shape never carrying secret-named fields, and a direct assertion the module
defines no router. Pure, mockable, no real provider/Keychain/MongoDB involved in any test.

**Not done, deliberately:** no production OAuth endpoint; no real token exchange, refresh, or revocation
against any provider; no change to `app/credentials.py`, `app/main.py`, Keychain, or MongoDB; P3.2.6 not
started.

### 32.4 Dependency and failure-mode notes (design-time, not yet exercised live)

Forged `state` → rejected (constant-time compare). Expired `state` → rejected. Replayed `state` → rejected
(the one-shot `used` flag makes this structural, not merely policy). A revoked credential's lifecycle
status is terminal — no transition back to `active` is legal in the state machine; whether the real
provider's token itself becomes unusable after revocation is a P3.2.5-implementation-time question, not
answered by this design layer. A refresh failure is modeled as `active`→`needs_reauth`, mirroring
`app.credentials::_mark_needs_reauth`'s already-accepted convention — never a silent-open failure.

### 32.5 Repository integrity

Branch `pre-asr-readiness` throughout; no staging, commit, push, reset, stash, clean, or branch switch.
Two new files added (`app/oauth_lifecycle.py`, `tests/test_oauth_lifecycle.py`); no existing file's
production code was modified. Full backend regression suite: **988 passed, 4 skipped, 0 failed**
(970 pre-existing + 18 new) — zero regressions. D2, D10, and every historical D9/§15 record are unchanged.
**P3.2.4 remains NOT OWNER-ACCEPTED. P3.2.5 remains NOT AUTHORIZED. P3.2.6 not started.**

*(Dated 2026-12-15 historical record, preserved as written. P3.2.4 has since been accepted within the
local-pilot scope — see §35. P3.2.5 remains NOT AUTHORIZED beyond Stage 1; P3.2.6 remains not started —
both unchanged by that acceptance.)*

## 33. P3.2.5 Stage 1 — OAuth foundation and callback security hardening, closure record (2026-12-16)

### 33.1 OAuth foundation (`app/oauth_lifecycle.py`, `app/oauth_providers.py`, `app/oauth_foundation.py`)

- **Provider configuration and validation** — `oauth_providers.ProviderConfig`: provider id, authorization/
  token endpoints, client id, redirect URI, scopes, PKCE requirement. No `client_secret` field exists at
  all (nothing in this stage performs a token exchange, so nothing would read one). `register_provider`/
  `get_provider_config` back an in-memory registry that ships empty — no real provider (Jira, Google, or
  otherwise) is pre-registered anywhere in this codebase.
- **OAuth state generation and validation** — `oauth_lifecycle.generate_oauth_state` (`secrets.
  token_urlsafe(32)`); `validate_oauth_state` rejects malformed/non-string input, mismatch (constant-time
  compare), and expiry (`now >= expires_at()`, inclusive of the exact boundary).
- **PKCE generation and verification** — `generate_pkce_pair`/`pkce_challenge_from_verifier`, RFC 7636 S256;
  verifier length and charset within RFC bounds; challenge verified against an independently computed
  SHA-256/base64url digest in tests.
- **Authorization initiation** — `oauth_foundation.create_pending_authorization`: generates state+PKCE,
  builds the authorization URL, persists a pending record bound to a specific, already-authorized
  `connector_id` in `db.oauth_pending_states` (TTL-indexed, `db.py::ensure_indexes`).
- **Callback validation without token exchange** — `oauth_foundation.validate_callback`: validates state/
  PKCE context and surfaces provider error responses, then stops — no authorization-code exchange, no
  credential persistence, anywhere in this function.
- **OAuth lifecycle and controlled audit-reason definitions** — `CredentialLifecycleStatus`
  (`pending_authorization`/`active`/`needs_reauth`/`revoked`, `revoked` terminal, no arbitrary self-
  transitions) and `OAuthAuditReason`, a closed six-code enum (`AUTHORIZED`, `AUTHORIZATION_FAILED`,
  `REAUTHORIZED`, `REFRESH_FAILED`, `REFRESH_SUCCEEDED`, `REVOKED_BY_USER`) — `OAuthAuditEvent.__post_init__`
  rejects anything that isn't an actual enum member, so free-form text (and anything it might contain) can
  never reach an audit event.
- **Protocol interfaces and disconnected adapters** — `TokenExchangeAdapter`, `CredentialPersistenceAdapter`,
  `RefreshAdapter`, `RevocationAdapter` (all `Protocol`s); `DisconnectedAdapter` is the only implementation
  that exists, and every one of its methods raises `NotImplementedError("...P3.2.4 is not owner-accepted")`
  unconditionally. A repository-wide search confirms no call site anywhere invokes `exchange_code`/
  `persist`/`refresh`/`revoke` outside their own `Protocol`/`DisconnectedAdapter` definitions.

### 33.2 Callback security hardening

- **Atomic single-use state consumption** — `oauth_foundation._consume_pending` uses a single
  `find_one_and_update({"state": state, "used": False}, {"$set": {"used": True}}, return_document=
  ReturnDocument.BEFORE)` call. This replaced an earlier design that did a separate `find_one` (read
  `used`) followed by a separate `update_one` (write `used=True`) — a real, confirmed race: two concurrent
  requests could both read `used=False` before either wrote, both pass validation, both "succeed."
- **Concurrent replay protection** — confirmed via a real-thread test (`test_concurrent_callbacks_on_the_
  same_state_only_one_succeeds`, `threading.Barrier`-synchronized): exactly one of two simultaneous
  callers succeeds, the other is cleanly rejected. Run 20 times standalone with no flakiness.
- **Expiry, unknown-state, and database-failure handling** — expiry still runs through the already-hardened
  `lifecycle.validate_oauth_state` (reused, not reinvented); an unknown state and a database failure (a
  mocked `find_one_and_update` exception) both propagate as rejections, never a false success.
- **Connector isolation** — a state issued for one connector can never resolve to a different connector
  (`test_two_connectors_pending_states_are_isolated_by_state_value`); a rejected/replayed callback against
  one connector's state leaves a different, still-valid connector's pending state completely untouched
  (`test_rejected_callback_does_not_corrupt_an_unrelated_connectors_pending_state`).
- **Callback exception-response redaction** — a simulated internal failure never leaks exception text or
  the raw `state`/`code` values into the HTTP response body (`app.main`'s own generic `server_error`
  handler) or into the access log.
- **No false connected status** — a successful callback-validation response explicitly states token
  exchange is not implemented; the connector's own persisted `status` is confirmed still `needs_reauth`
  afterward, never silently flipped to `active`.

### 33.3 Operational logging

All three repository-owned Uvicorn entrypoints now pass `access_log=False`:
- `scriptliv_api/run_staging.py`
- `scripts/local_validation/local_api.py`
- `scripts/local_validation_mac/local_api.py`

`app.main`'s `redacted_access_log` middleware (method + path only, never the query string, never headers,
never the body) remains the sole access-log line each of these three processes produces — confirmed for
the two local-validation scripts via a test that mocks `uvicorn.run` and asserts the `app` object they
pass to it is the same `app.main.app` singleton, with `redacted_access_log` present in its middleware
stack by name.

**Remaining operator requirement, not addressed by this record:** a Uvicorn process started any other
way — e.g. a bare `uvicorn app.main:app` CLI invocation for ad-hoc local development (one such process has
been directly observed running on this machine) — has its own default access-log setting and needs
`--no-access-log` passed explicitly by whoever starts it. That invocation lives outside this repository's
control and cannot be forced from inside it.

### 33.4 Test evidence

OAuth and local-validation regression (`test_oauth_providers.py`, `test_oauth_foundation.py`,
`test_oauth_api.py`, `test_oauth_lifecycle.py`, `test_local_validation_entrypoints.py`): **92 passed**.
Full backend suite: **1,062 passed, 4 skipped, 0 failed** — zero regressions.

### 33.5 Status boundaries

| Item | Status |
|---|---|
| P3.2.5 Stage 1 (OAuth foundation) | **IMPLEMENTATION COMPLETE** |
| Callback security hardening | **IMPLEMENTATION COMPLETE** |
| P3.2.5 overall | **NOT COMPLETE** |
| Token exchange | NOT IMPLEMENTED / GATED on P3.2.4 acceptance + separate authorization |
| Credential persistence | NOT IMPLEMENTED / GATED on P3.2.4 acceptance + separate authorization |
| Refresh | NOT IMPLEMENTED / GATED on P3.2.4 acceptance + separate authorization |
| Revocation | NOT IMPLEMENTED / GATED on P3.2.4 acceptance + separate authorization |
| Real provider integration | NOT IMPLEMENTED / GATED on P3.2.4 acceptance + separate authorization |
| P3.2.4 | **NOT OWNER-ACCEPTED** |
| D9 | 5 PASS, 3 DEFERRED |
| Criterion 14 (§15) | **UNRESOLVED** |
| D10 Option C(i) | OWNER APPROVED, local pilot only (2026-12-15) — unchanged |
| P3.2.6 | NOT STARTED |

**Stage 1's completion is an implementation milestone only. It does not satisfy any P3.2.4 acceptance
criterion, does not advance D9, does not resolve criterion 14, and does not authorize token exchange or
any other gated item above.** Those remain contingent on P3.2.4's own owner acceptance and a separate,
explicit authorization, exactly as recorded in every prior section of this document.

*(This table is the dated 2026-12-16 historical record, preserved as written. Criterion 14's row above is
superseded by the 2026-12-28 owner decision — see §32.2's own dated update and
`P3_2_4_D10_CRITERION_14_OWNER_DECISION_RECORD.md` — which resolved it for the approved local-pilot scope
only. The P3.2.4 row above is likewise superseded — see §35: the milestone itself was separately,
explicitly accepted by the owner on 2026-12-28, within the same local-pilot scope — a distinct act from
criterion 14's own resolution, not inferred from it. Every other row above is unchanged.)*

### 33.6 Repository integrity

Branch `pre-asr-readiness` throughout; no staging, commit, push, reset, stash, clean, or branch switch
performed to produce this record. No source file or test was modified by this documentation task. D2,
D10, and every historical D9/§15 record are unchanged.

## 34. Criterion 14/15 correction, and two independent OAuth additions (2026-12-16)

### 34.1 Criterion 14 vs. Criterion 15 — correction, no new evidence

A follow-up investigation (this date) re-verified §15 and §32.2 directly against source and confirmed:
**Criterion 14 is the P3.2.4 macOS Keychain requirement** ("the chosen local KEK-storage mechanism is
confirmed appropriate for the actual pilot machine's OS") — it has no OAuth content whatsoever. **Criterion
15 is the separate, OAuth-specific requirement** ("the OAuth tunnel-based callback approach is demonstrated
working end-to-end against at least one real provider's sandbox"). An investigation brief that day
conflated the two, asking OAuth-focused questions as if they bore on criterion 14; they do not. **No new
evidence was produced for either criterion by that investigation or by this section.** §32.1/§32.2 (D9,
criterion 14) and §33 (P3.2.5 Stage 1) stand exactly as previously recorded, unedited.

**Criterion 14 remains UNRESOLVED**, unchanged: 5/8 D9 rows pass, 3 remain deferred pending physical Mac
access, and the D10-relationship question remains an open owner decision (§32.2, unedited). *(Superseded
2026-12-28 — see §32.2's dated update and the D10/Criterion 14 owner decision record: the owner decision
this paragraph calls "open" has since been made, resolving Criterion 14 for the approved local-pilot scope
only. This paragraph is preserved as the accurate historical record as of 2026-12-16.)*

**Criterion 15 remains UNRESOLVED**, unchanged: no real provider has ever been registered in
`oauth_providers.py`'s registry (empty by design); no sandbox round trip has ever been run. **Still
accurate** — the 2026-12-28 decision is scoped to Criterion 14 only and does not touch Criterion 15.

### 34.2 Two independent OAuth additions (Category A: safe, no gate crossed)

Identified in the same follow-up investigation's own remediation plan as explicit, named gaps — now
closed, independent of P3.2.4 acceptance, real provider credentials, or any new owner approval:

- **Redirect-URI integrity regression guard.** There was no caller-supplied `redirect_uri` parameter
  anywhere in the connect flow to begin with (`ConnectIn` only ever carried `provider`) — this was
  already structurally safe, just unasserted. `test_oauth_foundation.py::
  test_authorization_url_always_uses_the_registered_redirect_uri` now locks this in: the built
  authorization URL's `redirect_uri` query parameter always matches the registered `ProviderConfig`'s own
  value. Prevents a future change from silently introducing a caller-controlled redirect without this
  failing.
- **Granted-scope validation.** `app/oauth_foundation.py`: `TokenExchangeResult` gained a
  `granted_scopes: list[str]` field; new `GrantedScopeError` and `validate_granted_scopes(requested,
  granted)` — a pure, stateless function (no network call, no persistence) that rejects a narrowed grant
  (the user denying some requested scope at the provider's consent screen) while explicitly tolerating a
  provider granting *more* than requested. This is the one place a future real `TokenExchangeAdapter`
  implementation is expected to call before any `CredentialPersistenceAdapter.persist` happens — not
  wired to anything real yet, since no real exchange exists (`DisconnectedAdapter` unchanged, still the
  only implementation, still raises unconditionally on every method).

**Deliberately NOT done, after consideration:** persisted audit-event logging (a new Mongo collection for
`OAuthAuditEvent` records) was considered and rejected for this pass — Stage 1 never produces a real
lifecycle transition (every connector stays `needs_reauth` throughout; `record_refresh_succeeded` and the
other reason codes have no real caller yet), so building persistence for events that cannot yet fire
would be exactly the kind of unnecessary abstraction this document has repeatedly instructed against.
Revisit when Stage 2 (gated below) gives these codes a real caller.

### 34.3 Tests and regression

`test_oauth_foundation.py`: +5 tests (redirect-URI guard, 4 scope-validation cases). Focused: **156
passed** (151 prior + 5 new). Full backend suite: **1,067 passed, 4 skipped, 0 failed** (1,062 prior + 5
new) — zero regressions.

### 34.4 Stage 2 (token exchange, persistence, refresh, revocation, real provider) — explicitly not started

Every item remains exactly as gated in §33.5: blocked on P3.2.4 owner acceptance (criterion 14, unchanged
by this section) **and** a separate, explicit owner authorization to proceed, **and**, for Criterion 15
specifically, real provider sandbox credentials that do not exist in this repository. `DisconnectedAdapter`
is unmodified and remains the only adapter implementation; no call site anywhere invokes `exchange_code`/
`persist`/`refresh`/`revoke` outside their own definitions (re-confirmed this date via repository-wide
search).

### 34.5 Repository integrity

Branch `pre-asr-readiness` throughout; no staging, commit, push, reset, stash, clean, or branch switch.
Modified: `app/oauth_foundation.py` (additive only — new dataclass field with a default-free addition to
`TokenExchangeResult`, which has no real caller yet so nothing breaks; new `GrantedScopeError`/
`validate_granted_scopes`), `tests/test_oauth_foundation.py` (+5 tests). No other source file touched. D2,
D10, criterion 14, criterion 15, and every historical §15/§30/§32/§33 record are unchanged — **not marked
complete, not reinterpreted.** P3.2.4 remains NOT OWNER-ACCEPTED. P3.2.5 overall remains NOT COMPLETE.
P3.2.6 not started.

*(Dated 2026-12-16 historical record, preserved as written. P3.2.4 has since been accepted within the
local-pilot scope — see §35. Criterion 15 remains independently UNRESOLVED, unchanged; P3.2.5 overall
remains NOT COMPLETE; P3.2.6 remains not started — none of these change as a result of P3.2.4's
acceptance.)*

### 34.6 Cross-document reconciliation (2026-12-16)

`phase3_readiness_audit.md` (P3.0) and `phase3_1_architecture_and_decisions.md` (P3.1) have each been
given a dated addendum pointing forward to this section (and to §30–§33) for the current Keychain/D9/D10
status, the Criterion 14/15 distinction, and the OAuth state-binding implementation detail — closing the
gap a reader of either earlier document alone would otherwise have. Neither of those documents' own
historical findings was edited or deleted; this document's own §30–§34 remain the single, unedited
source of record for everything they reference.

## 35. P3.2.4 — Final Owner Acceptance (2026-12-28)

### 35.1 Decision

**P3.2.4 — Credential Encryption and Local KEK Storage — ACCEPTED, 2026-12-28.**

| Field | Value |
|---|---|
| Milestone | P3.2.4 — Credential Encryption and Local KEK Storage |
| Decision | **ACCEPTED** |
| Decision date | 2026-12-28 |
| Decision authority | Authorized ScriptLiv project owner |
| Accepted scope | The explicitly bounded, single-operator, single-host, physically-controlled Mac mini local pilot |

**Owner decision statement, recorded verbatim:**

> I have reviewed the assembled P3.2.4 implementation and acceptance evidence and explicitly accept
> P3.2.4 within the approved local-pilot scope. This acceptance includes the previously documented
> Criterion 14 residual-risk decision under Option A. I understand that Keychain accessibility-class
> enforcement has not been independently technically verified, and I accept that uncertainty only within
> the approved pilot boundary. This decision does not establish production readiness or authorize
> subsequent gated milestones.

This is a **separate, distinct owner act** from the 2026-12-28 Criterion 14 / Option A decision recorded
in `P3_2_4_D10_CRITERION_14_OWNER_DECISION_RECORD.md` §6–§7 — that decision resolved one named acceptance
criterion; this decision is the milestone's own final, holistic review-and-acceptance act called for by
§13's own P3.2.4 entry ("Owner approval gate: explicit review of the real encryption implementation...").
Both happened on the same date; neither is inferred from the other.

### 35.2 Criterion-by-criterion status at acceptance

| Criterion | Status | Basis |
|---|---|---|
| 8 — Credential records never expose plaintext tokens | **VERIFIED** | Deterministic test evidence (`tests/test_credentials.py`), independent of Keychain accessibility enforcement |
| 12 — All new functionality has automated tests (as applied to P3.2.4) | **VERIFIED** | 59 tests, all passing |
| 13 — Rollback/migration compatibility documented (as applied to P3.2.4) | **VERIFIED as documented; rollback has not been exercised** | §13's own P3.2.4 rollback note; no rollback drill performed, none required by the criterion's own stated bar |
| 14 — Local KEK-storage mechanism confirmed appropriate for the real pilot machine | **RESOLVED within the approved local-pilot scope, via explicit owner acceptance of residual risk — NOT a technical verification** | 2026-12-28 Option A decision (§32.2's own update; decision record §6–§7), unchanged and not reinterpreted here |

This acceptance does not upgrade criterion 14's own nature from residual-risk acceptance to technical
verification — restated explicitly because it is the single most important distinction in this record:
**the Keychain accessibility attribute remains unobservable and unverified on this machine's current
configuration.** What changed on 2026-12-28 is that the owner reviewed this exact fact and chose to
proceed within a bounded scope, not that the fact itself changed.

### 35.3 What this acceptance does NOT do

- Does not technically verify the Keychain accessibility attribute.
- Does not remove or reinterpret the Criterion 14 residual risk already accepted.
- Does not expand approval beyond the single-operator, single-host, physically-controlled Mac mini local
  pilot.
- Does not resolve Criterion 15 — **Criterion 15 remains independently UNRESOLVED**: no real OAuth
  provider has ever been registered in `oauth_providers.py`'s registry; no sandbox round trip has ever
  been run.
- Does not accept P3.2.5 — P3.2.5 overall remains **NOT COMPLETE**. Criteria 9 and 10 remain under
  P3.2.5, unaffected. Criterion 16 remains outside P3.2.4's scope (P3.2.4 introduces no HTTP endpoint).
- Does not authorize P3.2.5 Stage 2 (real token exchange, credential persistence, refresh, revocation,
  real provider integration) — all remain gated on their own separate authorization, now that P3.2.4's
  acceptance clears *that specific* dependency named in §13, but **not** the separate authorization
  itself, which this record does not grant.
- Does not authorize P3.2.6 — not started.
- Does not establish production readiness.
- Does not authorize multi-user, multi-tenant, hosted, or production deployment.

### 35.4 Reassessment triggers — unchanged, remain active

All 5 of D10 §30.12's own mandatory reassessment triggers remain active and are restated here verbatim,
unchanged by this acceptance:

1. Production deployment beyond the local pilot.
2. Multi-user or multi-tenant hosting.
3. A change to the execution context (e.g. from the undetermined user-context status to a confirmed
   system-context `LaunchDaemon`, or vice versa).
4. A change to the credential-storage architecture.
5. Loss of the physical-control assumptions this deployment currently relies on.

**Any one of these occurring reopens Criterion 14 — and, by extension, this milestone acceptance's own
scope — for reassessment from scratch. This record grants no advance approval for any expanded
deployment.**

### 35.5 Documentation housekeeping — two pre-existing inconsistencies, annotated, not changed

Carried forward from the prior acceptance audit, inspected again against current source wording:

1. **§13's P3.2.4 entry still reads "Acceptance criteria: criterion 8" only** — criterion 14 was added
   later and, by its own text ("before P3.2.4 is considered complete"), also gates this milestone, but
   §13's own line was never updated to say "criteria 8, 14." The original §13 wording is preserved
   unedited above; this is noted here as a documentation-completeness observation, not a retroactive
   change to what was required — both criteria were in fact assessed in §35.2.
2. **§13's original P3.2.4 text describes lost-KEK behavior as producing a "mark connector revoked"
   outcome; the actual implemented and tested behavior is `needs_reauth`** (confirmed:
   `app/credentials.py`'s `_mark_needs_reauth`, and
   `tests/test_credentials.py::test_missing_kek_marks_credential_needs_reauth_not_a_new_kek`). This is a
   planning-doc-vs-implementation terminology drift from early in the milestone's design, not a technical
   gap — every later closure record in this document (§21–§34) consistently uses and tests
   `needs_reauth`. The original §13 wording is preserved unedited above; this note exists so a future
   reader doesn't mistake the drift for an open requirement.

### 35.6 Repository integrity

Branch `pre-asr-readiness` throughout; no staging, commit, push, reset, stash, clean, or branch switch
performed to produce this record. No application source code or test was modified. No test was run as
part of producing this record — the test counts and names cited in §35.2/§35.5 are drawn from already-
existing, already-verified prior records (§21–§34), not freshly executed here. D2, D10, Criterion 14's
own prior resolution, Criterion 15, and every other historical closure record remain unchanged.

**P3.2.4 is ACCEPTED, 2026-12-28, within the approved local-pilot scope. P3.2.5 overall remains NOT
COMPLETE. P3.2.5 Stage 2 remains unauthorized. P3.2.6 remains not started. Criterion 15 remains
independently UNRESOLVED.**

## Repository integrity confirmation

This document is new; it did not exist before this task. Files touched by this overall task: this document
(new), `docs/phase3_workflow_integrations/phase3_1_architecture_and_decisions.md` (updated, §19/§20 added),
and `docs/phase0/PHASE0_DECISION_REGISTER.md` (one row's dated addendum, explicitly authorized by this task's
own instruction to "update D-08" — not one of the 19 pre-existing tracked changes, a new, deliberate,
in-scope edit). The 19 original pre-existing tracked files are unchanged — none were opened or edited by this
task. No application source, test, schema, migration, environment file, or dependency manifest was touched.
No encryption key was created. No OAuth application was created. No Google or Jira account was connected. No
live external API was called. No Cashfree or Stripe code was modified. No staging, commit, push, or
destructive git operation occurred.

**Update 2026-12-12 (P3.2.3 preparation task):** this task added §20 (P3.2.3 preparation — connector
ownership and permission model) and the corresponding new items 8-12 to §19's decision list, both to this
document only. No other file was opened or edited by this task. No application source, test, configuration,
database schema, or migration was created or modified — this was a read-only inspection of
`app/workspaces.py`, `app/routers/workspaces.py`, `app/db.py`, `app/main.py`, `app/deps.py`,
`app/email_providers.py`, `app/config.py`, the existing `test_workspaces*.py` files, both P3.1/P3.2
architecture documents, and the P3.0 readiness audit — plus this one documentation edit. No connector,
credential, or OAuth code exists anywhere in this repository as a result of this task, before or after. No
Git state (staging, commit, push, reset, stash, clean, or branch switch) was touched. P3.2.3 implementation
is **not** authorized by this update.

**Update 2026-12-12 (P3.2.3 decision-finalization task):** this task added §20.13 (the five outstanding
P3.2.3 decisions, formally tabled: D1 multiple connectors, D2 dangling grants, D3 workspace deletion, D4
connector router timing, D5 `granted_action_types` taxonomy) and §20.14 (readiness classification: 2 —
ready after specific owner decisions), both to this document only, under the existing §20. No decision was
marked `OWNER APPROVED` — every one is `PROPOSED` except D3, marked `BLOCKED` on P3.1 §17 item 7 unchanged.
§13's P3.2.1/P3.2.2 acceptance records, §18's P3.2.2 preparation, §19's existing items 1-7, and §20.1-20.12
are unmodified — this task refined the decision list already pointed to from §19 items 8-12 and §20.11; it
did not duplicate or contradict any of it. No application source, test, configuration, database schema, or
migration was created or modified. No router or implementation file was created. No P3.2.4/P3.2.5/P3.2.6
work was started. No Git state (staging, commit, push, reset, stash, clean, or branch switch) was touched.
P3.2.3 implementation is **not** authorized by this update.

**Update 2026-12-12 (owner approval of D1/D2/D4/D5, same day, separate exchange):** the owner replied "I
approve" to the decision-finalization report above; a direct follow-up question confirmed this covers D1
(allow multiple connectors per provider), D2 (auto-delete a removed member's user-specific grants), D4
(build the connector router now, not deferred to P3.2.5), and D5 (the five generic `granted_action_types`
categories) — **explicitly not** authorization to begin P3.2.3 implementation. §20.13.1/.2/.4/.5's own
`Owner approval status` rows were updated in place to `OWNER APPROVED (2026-12-12)`; §19 items 8, 9, 11, 12
were updated to match (struck through, resolved); §20.14's classification was updated from 2 to 1 ("ready
for implementation authorization," not implementation itself). D3 (workspace deletion) is unaffected,
remains `BLOCKED` on P3.1 §17 item 7. This update modified only this document. No application source, test,
configuration, database schema, or migration was created or modified. No Git state (staging, commit, push,
reset, stash, clean, or branch switch) was touched. **P3.2.3 implementation is still not authorized.**

**Update 2026-12-12 (P3.2.3 implementation, separately and explicitly authorized, P3.2.3 ONLY):** this
task added §20.15 (implementation record: files, data model, ownership/permission enforcement, D2 cleanup
behavior, API contract, test results, known limitations, acceptance recommendation) to this document.
Application changes: new `app/connectors.py`, `app/routers/connectors.py`,
`tests/test_connectors.py`, `tests/test_connectors_api.py`; minimal, single-purpose edits to `app/db.py`
(new indexes only), `app/main.py` (router registration only), and `app/routers/workspaces.py` (D2's one
authorized call-site swap). `app/workspaces.py` has zero lines changed — P3.2.1/P3.2.2 were not reopened or
redesigned. No P3.2.4/P3.2.5/P3.2.6 code was written. No workspace-deletion code was written (D3 remains
BLOCKED, untouched). No Cashfree, Stripe, Phase 1/2, Canary, or Svarah file was opened. Focused tests: 55
passed (`test_connectors.py` + `test_connectors_api.py`); `test_workspaces.py`/`test_workspaces_api.py`
unchanged at 63 passed. Full regression: 911 passed, 4 skipped (was 856/4 before this task — +55 net, zero
regressions). No Git state (staging, commit, push, reset, stash, clean, or branch switch) was touched at
any point; branch remained `pre-asr-readiness` throughout. **P3.2.3 is implemented and tested; it is NOT
marked owner-accepted by this update — that remains a separate decision.**

**Update 2026-12-12 (P3.2.3 read-only security review, separate exchange, no files modified):** a focused
review of provider-identifier safety and connector ownership consistency found no real vulnerability.
Two theoretical, database-corruption-only gaps were identified (an unhandled `KeyError`→500 on a
directly-tampered/malformed ownership field, rather than a clean `ConnectorNotFound`→404; and missing test
coverage for a directly-tampered field or an adversarial `provider` string) — both fail closed regardless,
neither is reachable through any API endpoint. Recommendation given: safe to accept. This review modified
no files; Git state was unchanged throughout.

**Update 2026-12-12 (Owner acceptance, SIGNED):** the owner reviewed the P3.2.3 implementation and the
security review above and replied "I accept." §13 now carries the formal **P3.2.3 Owner Decision (SIGNED
2026-12-12): Accepted** record, and the top-of-document status banner was updated accordingly. The two
theoretical gaps from the security review are carried forward as disclosed, non-blocking notes within that
acceptance record, not hidden and not treated as defects requiring rework. **Milestone 3.2.3 (Connector
Ownership and Permission Model) is formally closed as ACCEPTED.** This update modified only this document
(§13's acceptance record, the top status banner, and this footer addendum) — no application source, test,
configuration, schema, or migration was touched, and no Git state (staging, commit, push, reset, stash,
clean, or branch switch) was touched. P3.2.4 is **not** authorized by this acceptance — that remains a
separate, future decision, per the same two-step discipline applied to every P3.2.x milestone so far.

**Update 2026-12-14 (P3.2.4 preparation task, read-only, no files modified beyond this document):** added
§21 (P3.2.4 preparation — local-first encrypted credential storage: confirmed architecture, connector-
foundation inspection, macOS Keychain feasibility, the proposed `ConnectorCredential` model, the
envelope-encryption lifecycle, failure/recovery analysis, the nine-test readiness matrix, security
requirements, dependencies/unresolved decisions, and a two-part readiness classification). Investigation
included genuine, read-only, VERIFIED-LIVE commands run on this confirmed pilot machine (`security`
CLI availability and subcommand list, `list-keychains`, a read-only `find-generic-password` search
confirming the exact "item not found" error signature, a check for existing LaunchAgents/LaunchDaemons
[none exist for ScriptLiv], and a check for installed crypto/keyring Python packages [none installed]) —
**no Keychain item was created, modified, or deleted; no Keychain was locked or unlocked; no dependency was
installed.** No application source, test, configuration, database schema, or migration was created or
modified. No P3.2.4/P3.2.5/P3.2.6 code was written. D3 remains `BLOCKED`, untouched. No Cashfree, Stripe,
Phase 1/2, Canary, or Svarah file was opened. No Git state (staging, commit, push, reset, stash, clean, or
branch switch) was touched; branch remained `pre-asr-readiness` throughout. **P3.2.4 preparation is
complete; implementation remains unauthorized.**

**Update 2026-12-14 (P3.2.4 final architecture decisions, read-only, no files modified beyond this
document):** added §22, resolving §21's nine open items as `P3.2.4-D1` through `P3.2.4-D9`, each with a
recommendation, rationale, alternatives, security/operational implications, test plan, and an explicit
`PROPOSED — AWAITING OWNER APPROVAL` status — **none marked `OWNER APPROVED`, none marked `BLOCKED`**, per
this task's own instruction. New VERIFIED-LIVE evidence gathered on this confirmed pilot machine, read-only
only: `Security.framework`'s presence at the standard system path, and — the most consequential finding —
the API's own venv Python interpreter is **ad-hoc code-signed** (`codesign -dv`), directly informing the
D4 access-control recommendation (prefer the stable `/usr/bin/security` CLI over an ACL keyed to a
binary whose signature will change on the next interpreter upgrade). **No Keychain item was created,
modified, or deleted; no Keychain was locked or unlocked; no LaunchAgent/LaunchDaemon was created; no
dependency was installed.** No application source, test, configuration, database schema, or migration was
created or modified. No P3.2.4/P3.2.5/P3.2.6 code was written. D3 (workspace deletion) remains `BLOCKED`,
untouched — unrelated to and not resolved by this section's own `P3.2.4-D` numbering. No Cashfree, Stripe,
Phase 1/2, Canary, or Svarah file was opened. No Git state (staging, commit, push, reset, stash, clean, or
branch switch) was touched; branch remained `pre-asr-readiness` throughout. **P3.2.4 architecture
recommendations are ready for owner review. Implementation remains unauthorized.**

**Update 2026-12-14 (P3.2.4-D2/D4/D8 security re-review, read-only, no files modified beyond this
document):** added §23, refining three of §22's nine decisions without rewriting them. **D2:** superseded
`AfterFirstUnlockThisDeviceOnly` with `WhenUnlockedThisDeviceOnly` for the current, fully-interactive
milestone (narrower exposure, zero cost today, a known rotation-equivalent migration path if an unattended
mode is ever separately authorized) — also distinguished three previously-conflated "no GUI session" states
(screen-locked, full-logout, pre-login) and confirmed none is assumed, all still require D9's real
experiment. **D4:** found a concrete, non-theoretical secret-exposure path — `security add-generic-
password -w <secret>` exposes the KEK via process argv (visible via `ps` to any local user) for the
one-time creation step specifically; refined the recommendation to split reads (CLI, stdout-safe) from the
create step (native API or a confirmed stdin path, never `-w`), and added an absolute rule against ever
writing the KEK to a temp file. **D8:** confirmed cross-connector/cross-type AAD binding is sound; found
the credential ciphertext's AAD is NOT version-specific (a stale ciphertext for the same connector+type
pair would still authenticate after a refresh, since `updated_at`/`version` is not part of the AAD) and
recommended adding a `version` field to it; also found §21.4's data model has no stated unique index on
`(connector_id, credential_type)`, which D8's own AAD scheme implicitly assumes — recommended adding one.
Every finding is `PROPOSED — AWAITING OWNER APPROVAL`; none is `BLOCKED`; none is self-approved. No
application source, test, configuration, database schema, or migration was created or modified. No Keychain
item was created, modified, locked, or unlocked. No dependency was installed. D3 remains `BLOCKED`,
untouched, unrelated to this review. No Cashfree, Stripe, Phase 1/2, Canary, or Svarah file was opened. No
Git state (staging, commit, push, reset, stash, clean, or branch switch) was touched; branch remained
`pre-asr-readiness` throughout. **P3.2.4 implementation remains unauthorized.**

**Update 2026-12-14 (owner approval of D2/D4/D8's §23 refinements, same day, separate exchange):** the
owner replied "I approve D2, D4, and D8" to the security-review report above. §23.2/§23.4/§23.5's own
`Owner approval` lines were updated in place to `OWNER APPROVED (2026-12-14)`; §23.6's and §22's decision
summary tables were updated to match (§22's rows struck through and cross-referenced to §23's now-approved
refinement, not overwritten). **Approved:** D2 = `WhenUnlockedThisDeviceOnly`; D4 = the read/write split
(CLI for reads, native API or confirmed stdin for the one-time KEK creation, never `-w`-argument creation);
D8 = adding a `version` field to the credential ciphertext's AAD plus a unique `(connector_id,
credential_type)` index. **This approval does NOT satisfy D9** — D2 and D4 specifically still require the
real-machine experiments (§22-D9) before either can be considered validated, regardless of this approval;
D8 needs no real-machine validation. D1/D3/D5/D6/D7/D9 remain `PROPOSED — AWAITING OWNER APPROVAL`,
untouched by this exchange. This update modified only this document. No application source, test,
configuration, database schema, or migration was created or modified. No Keychain item was created,
modified, locked, or unlocked. No dependency was installed. D3 (workspace deletion) remains `BLOCKED`,
unrelated. No Git state (staging, commit, push, reset, stash, clean, or branch switch) was touched; branch
remained `pre-asr-readiness` throughout. **P3.2.4 implementation remains unauthorized** — approving these
three decisions is not a request to build anything; a separate, explicit implementation authorization is
still required.

**Update 2026-12-14 (remaining six decisions approved; P3.2.4 implementation separately authorized):** the
owner replied "Finish the remaining six decisions, then authorize P3.2.4 implementation separately,"
adopting §22's own stated recommendations as-is for D1 (generic-password item), D3 (stay interactive now;
LaunchAgent only if a future unattended milestone is separately authorized), D5 (bounded background retry
only — fixed at implementation time to 3 attempts, 30s exponential backoff base, mirroring
`account_deletion.py`'s own existing constant — never a request-triggered retry, never a replacement KEK),
D6 (no plaintext KEK export, ever), D7 (three credential types: `oauth2_access_token`/
`oauth2_refresh_token`/`api_key`), and D9 (the 8-row real-machine experiment table as the acceptance
criteria). All nine P3.2.4-D decisions (§22/§23) are now `OWNER APPROVED`. **Separately, and explicitly,
the owner then authorized P3.2.4 implementation.** This authorization covers building the deterministic,
machine-independent layer (data model, envelope-encryption lifecycle, Keychain-read integration via the
approved `security` CLI mechanism) — it does **not** itself perform any of D9's real-machine experiments
(reboot, logout, locked-Keychain, KEK deletion), which remain separate, explicit, physically disruptive
actions requiring their own confirmation regardless of this authorization, and does not create a real KEK
item via the still-unresolved creation path (§23.3/§23.4: native API vs. a confirmed stdin path, neither
built or tested against a real Keychain in this pass). The implementation record is in §24.

**Update 2026-12-14 (P3.2.4 implementation):** added §24. Implemented `app/credentials.py` (envelope
encryption, the `connector_credentials` data model, the `KeychainKEKStore` abstraction) and
`tests/test_credentials.py` (26 tests). Modified, minimally: `app/connectors.py` (`revoke_connector`'s one
anticipated extension, §20.7), `app/db.py` (one new unique index), `requirements.txt` (`cryptography>=42`,
added only after the owner explicitly confirmed lifting the standing "no dependency installation"
restriction via a direct question — not assumed from the terse authorization message alone). `app/
workspaces.py` and `app/routers/connectors.py`: zero lines changed. Focused tests: 26 passed; combined
with the untouched P3.2.3/P3.2.2 suites: 118 passed, unchanged. Full regression: 937 passed, 4 skipped
(was 911/4 before this task — +26 net, zero regressions). Git baseline (85 lines) compared after: exactly
3 new status lines (`requirements.txt` modified; two new untracked files) — explained in full in §24. No
real Keychain item was created, modified, or deleted. No D9 real-machine experiment was performed. No
Phase 1/2, Cashfree, Stripe, Canary, or Svarah file was opened. No Git operation (staging, commit, push,
reset, stash, clean, branch switch) was performed; branch remained `pre-asr-readiness` throughout.
**P3.2.4's deterministic layer is implemented and tested; it is NOT marked owner-accepted — full
acceptance remains blocked on D9's real-machine experiments, a separate, later, explicitly-confirmed
step.**

**Update 2026-12-16 (initial KEK creation implemented):** added §25. Implemented `CLIKeychainKEKStore.
create()` (stdin-based, via `-w` as the last argument — Apple's own documented safe convention,
VERIFIED-LIVE) and `get_or_create_kek()` (exactly-once, race-tolerant, mirroring `_ensure_owner_
membership`'s accepted precedent). **New disclosed finding, reported rather than absorbed:** the
`security` CLI has no documented way to set `kSecAttrAccessible` at all — the approved D2 accessibility
class is not enforced by this path; resolving this is now an explicit, additional D9 prerequisite. 10 new
tests (one stale test removed); full regression 947 passed, 4 skipped (was 937/4 — +10 net, zero
regressions). Git status byte-identical to baseline (88 lines) — both touched files were already
untracked/modified before this task. **No real Keychain item was created, modified, or deleted** (`security
list-keychains -d user` confirmed unchanged before and after — the single pre-existing login keychain).
No Git operation performed; branch remained `pre-asr-readiness` throughout. No P3.2.5 work started. **P3.2.4
remains NOT owner-accepted — the accessibility-class gap is an additional, explicit reason acceptance must
wait for real-machine work and/or a native-API implementation.**

**Update 2026-12-16 (accessibility-gap investigation, read-only, no files modified beyond this document):**
added §26. **Recommendation:** a small Swift script (not a new Python dependency, not hand-rolled ctypes/
CFDictionary bindings) invoked via `swift <script>.swift`, reading the KEK from stdin, calling `SecItemAdd`
with `kSecAttrAccessibleWhenUnlockedThisDeviceOnly` explicitly — the only investigated option that sets
this attribute directly, officially, without a new Python dependency, and without untested low-level FFI
code. Key findings: `kSecAttrAccessible` belongs to the newer unified `SecItem` API, not the legacy
`SecKeychainAddGenericPassword` API (ruling out the simplest ctypes path entirely); the Swift toolchain is
already present on this machine (VERIFIED-LIVE); invoking via the interpreter (`swift <file>`) rather than
a precompiled binary preserves the same ACL-stability property already established for `/usr/bin/security`
(a precompiled binary would be ad-hoc signed, reintroducing D4's own already-flagged fragility). **A
5-step real-Keychain experiment is described precisely in §26.7 and explicitly NOT performed — authorization
requested, not assumed.** No application code was modified, no dependency installed, no real Keychain item
created, modified, or deleted (`security list-keychains -d user` unchanged throughout; `security
dump-keychain` deliberately not run, even read-only, since it would enumerate the user's entire real,
unrelated Keychain contents). No Git operation performed; branch remained `pre-asr-readiness` throughout.
**P3.2.4 remains NOT owner-accepted. P3.2.5 remains unauthorized.**

**Update 2026-12-16 (post-experiment native-access investigation, read-only, no files modified beyond this
document):** added §27, analyzing the §26.7 real experiment's own result. **Root cause identified:** the
observed hang was an ACL/identity mismatch — `SecItemAdd` (Swift) succeeded, including setting
`kSecAttrAccessibleWhenUnlockedThisDeviceOnly`, but `/usr/bin/security` (a different process) was not
trusted to read the item it didn't create, triggering an authorization path (`SecurityAgent` appeared)
that hung rather than failing cleanly in this non-interactive context — not an accessibility-class
failure. **Recommendation:** use the same Swift-helper identity for both creation and retrieval (never
mixing it with the CLI), with a mandatory short timeout on every Keychain-touching call regardless, as
defense in depth. A persistent helper process, PyObjC, ctypes, and a precompiled binary were each
re-evaluated and not recommended, for the reasons in §27.4. Proposed a refined `KeychainKEKStore`
contract (`create_kek`/`get_kek`/`get_or_create_kek`/`verify_kek_accessibility`) and a 5-item real-machine
experiment list, none performed. No application code was modified, no dependency installed, no real
Keychain item was created, read, modified, or deleted, no `security dump-keychain` was run, no LaunchAgent/
LaunchDaemon was created, no reboot/logout experiment was performed. No Git operation performed; branch
remained `pre-asr-readiness` throughout. **P3.2.4 remains NOT owner-accepted. Implementation changes and
further real-Keychain experiments require separate explicit authorization. P3.2.5 remains unauthorized.**

**Update 2026-12-16 (unified native Swift Keychain implementation):** added §28. Implemented `app/
keychain_helper.swift` (one Swift script for create/retrieve/verify, JSON stdout, stdin-only secret
passing) and `SwiftKeychainKEKStore` in `app/credentials.py`, replacing `CLIKeychainKEKStore` entirely —
every KEK operation now uses the same identity, eliminating the cross-identity ACL mismatch the real
experiment (§26.7) proved causes a hang. Added `KEKAuthorizationTimeout`, distinct from `KEKNotFound`/
`KEKAccessError`. Every Keychain-touching subprocess call has its own mandatory, bounded timeout.
`get_or_create_kek()` itself was not modified — its existing race-tolerant logic composes unchanged with
the new store. Focused tests: 47 passed (was 36, +11 net — 3 removed including the one live-Keychain
test, 14 added). Full regression: 958 passed, 4 skipped (was 947/4 — +11 net, zero regressions). Git
baseline (88 lines) compared after: exactly one new line, `app/keychain_helper.swift`. **No real Keychain
item was created, read, modified, or deleted at any point** (`security list-keychains -d user` confirmed
unchanged before and after). No `security dump-keychain` run, no LaunchAgent/LaunchDaemon created, no
authorization dialog triggered, no dependency installed. No Git operation performed; branch remained
`pre-asr-readiness` throughout. No P3.2.5 work started. **P3.2.4 remains NOT owner-accepted — the
real-machine experiments (§27.7/§22) are the one remaining gate, none performed or authorized by this
task.**

**Update 2026-12-16 (verify_accessibility extraction fix + confirmation probe):** added §29. Fixed
`app/keychain_helper.swift`'s `verify` case — never again fabricates `"unknown"` as a successful result;
three explicit, fail-closed outcomes instead. 5 new tests (52 total in `test_credentials.py`); full
regression 963 passed, 4 skipped (was 958/4 — +5 net, zero regressions). Ran one isolated real-Keychain
probe (`test-accessibility-probe-v3`, never real KEK identifiers): create+retrieve via the same identity
succeeded again with no hang and no `SecurityAgent` (independently reconfirms §28's own fix); the fixed
verify correctly failed closed instead of lying, revealing the REAL cause — `kSecAttrAccessible` is absent
from the returned attribute set entirely (`available_keys` shows only `acct/cdat/class/labl/mdat/svce`),
not a casting bug. **New, more significant open question, not resolved:** whether D2's accessibility
class is meaningfully enforced on macOS's legacy file-based keychain at all, or whether
`kSecUseDataProtectionKeychain` is required — flagged, not investigated further (would need its own
separately-authorized probe). Test item deleted and absence confirmed before this task ended; no real
Keychain item survives; `security list-keychains -d user` and a `ps aux` check both confirm no residue. No
`security dump-keychain` run, no dependency installed, no D9/reboot/logout experiment performed. No Git
operation performed; branch remained `pre-asr-readiness` throughout. **P3.2.4 remains NOT owner-accepted —
§29.5's follow-up investigation is now an additional, explicit prerequisite alongside D9.**
