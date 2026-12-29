# P3.2.4 — Criterion 14 (Keychain/KEK) Acceptance Test Plan

**Status: PLAN ONLY. No test in this document has been executed by this task. "Actual result" and
"Pass/fail" are PENDING throughout, left for the owner/operator to fill in when each test is actually run.
This document does not claim P3.2.4 acceptance, does not change Criterion 14 or 15, and does not start
OAuth Stage 2 or P3.2.6.**

Source of truth: `docs/phase3_workflow_integrations/phase3_2_implementation_plan.md` §15 (acceptance
criteria), the P3.2.4-D9 experiment table, §30 (D10), §32 (D9 pass/deferred record). This plan
consolidates and formalizes that existing record into a single, rigorous, test-ID'd acceptance checklist
for Criterion 14 — it does not replace or override any of it.

## 1. What Criterion 14 requires (verbatim, §15)

> 14. **(Added)** The chosen local KEK-storage mechanism is confirmed appropriate for the actual pilot
> machine's OS before P3.2.4 is considered complete — not assumed from this dev environment's own OS.

Held explicitly UNRESOLVED in §32.2, pending (1) the 3 deferred D9 rows below and (2) a separate owner
ruling on whether D10's residual-risk acceptance (§30.12) satisfies this criterion within its own approved
local-pilot scope, or whether the deferred rows are required regardless.

## 2. Implementation inspected for this plan

- **KEK generation/storage:** `app/credentials.py::get_or_create_kek` (race-tolerant create-or-retrieve) →
  `SwiftKeychainKEKStore.create`/`.retrieve` → `app/keychain_helper.swift` (`create`/`retrieve`/`verify`
  cases), invoked via `/usr/bin/swift <script>.swift`, `kSecAttrAccessibleWhenUnlockedThisDeviceOnly`
  requested on every create.
- **Keychain access/retrieval flow:** one shared Swift helper identity for every operation (no cross-
  process ACL mismatch); `KEK_SUBPROCESS_TIMEOUT_SECONDS = 5` bounds every call;
  `verify_kek_accessibility_matches_expected` (line 254) checks the *reported* value, not independent
  real-world enforcement (§30.1–3's own finding).
- **Credential encryption/decryption:** `generate_dek`, `encrypt_credential`/`decrypt_credential` (AES-
  256-GCM, AAD = connector_id+credential_type+version), `wrap_dek`/`unwrap_dek` (AAD = credential `_id`
  only), `create_credential`, `decrypt_credential_for_internal_use`, `rotate_kek`.
- **Startup/restart behaviour:** no caching anywhere in `SwiftKeychainKEKStore` — every call is a fresh
  subprocess invocation against the real Keychain; confirmed by a real isolated-process restart test
  (§32/D9 "Process restart" row).
- **Error handling/recovery:** `KEKNotFound`, `KEKAccessError`, `KEKAuthorizationTimeout`,
  `CredentialIntegrityError`, `CredentialNeedsReauth` — `_mark_needs_reauth` is the one place a credential
  ever moves to `needs_reauth` as a result of a KEK/integrity failure; no silent new-KEK creation anywhere.
- **Existing automated tests:** `tests/test_credentials.py`, 59 tests, all mocked (no real Keychain) —
  round-trip, tamper (ciphertext/nonce/wrapped-DEK), cross-connector/cross-type ciphertext rejection,
  version-replay rejection, duplicate-type rejection, missing/locked/corrupted-credential handling,
  rotation, timeout/no-retry, source-level regression guards (the `'?? "unknown"'` fabrication guard, no
  temp-file usage).
- **Outstanding acceptance conditions:** per §32.1/§32.2 — D9 rows 6 (reboot/LaunchAgent), 7 (locked
  Keychain), and "no active GUI session" remain DEFERRED (physical Mac access required); the D10-
  relationship owner ruling remains open.

## 3. Test plan

Test IDs `C14-01` through `C14-10`, matching this task's 10 required categories. "Prior evidence" cites
already-existing, already-executed results (D9 rows, or mocked unit tests) where they exist — this is
informational, not a substitute for actually running the test as formally specified here; "Actual
result"/"Pass/fail" are left PENDING regardless of what prior evidence exists, since this document itself
has not executed anything.

---

### C14-01 — Initial KEK creation

- **Preconditions:** no existing item at the disposable test identifier; real Mac mini, interactive login
  session.
- **Procedure:** call the real create-or-retrieve function twice in quick succession (two sequential calls,
  no cache between them) against a newly-created, disposable Keychain item.
- **Expected result:** exactly one item exists afterward; both calls return identical key bytes; no
  duplicate-item error surfaces as a user-visible failure.
- **Actual result:** PENDING.
- **Evidence required:** timing/byte-comparison log, Keychain item count before/after, cleanup
  confirmation (`KEKNotFound` post-delete).
- **Pass/fail:** PENDING.
- **Prior evidence:** D9 row 1 — **PASS** (§32.1, dated entry; this exact procedure already run and
  passed against a disposable identifier).

### C14-01b — Concurrent KEK creation (independent processes)

Distinct from C14-01: C14-01 uses two *sequential* calls in one process; this test uses genuinely
*independent, concurrently-running processes*, which can race at the OS/Keychain level in a way a single
process's sequential calls cannot.

- **Preconditions:** no existing item at a disposable test identifier, distinct from any identifier used
  by C14-01; real Mac mini, interactive login session.
- **Procedure:** launch two independent OS processes at (as close to) the same time, each invoking the
  real `get_or_create_kek` create-or-retrieve function against the SAME disposable Keychain identifier,
  with no coordination between the two processes beyond their shared start time.
- **Expected result:** exactly one Keychain item exists afterward; both processes return identical key
  bytes; no duplicate-item error surfaces as a user-visible failure in either process; neither process
  hangs or crashes.
- **Actual result: EXECUTED 2026-12-15, ~22:36 UTC. PASS.**
  - **Environment:** macOS 26.7.1 (BuildVersion 25G241), `snypartech` session, interactive login.
  - **Disposable identifier:** `com.snypar.scriptliv.test-c14-01b-kek` / `test-c14-01b-acct` — confirmed
    absent before the test, confirmed absent again after cleanup.
  - **Launch:** two independent Python 3 processes started from the same parent shell command via
    backgrounded subshells, at essentially the same instant (launch timestamp
    `2026-12-15T22:36:31.032460000Z`).
  - **Process identifiers and exit status:** PID 46512 — `status=ok`, elapsed 0.855s. PID 46514 —
    `status=ok`, elapsed 0.852s. Neither process errored, hung, or crashed.
  - **Key-byte comparison (never the raw key itself):** both processes reported `length=32` and the
    identical SHA-256 digest `b8b456189024f14436fc8ae4ae6ebc994a9b7df30e88c1d12829c849cb8d8555` — i.e.
    byte-identical keys, confirmed without ever printing the key.
  - **Keychain item-count result:** a single `retrieve()` call after both processes completed returned the
    same 32-byte key with the same SHA-256 digest — consistent with exactly one item existing; no
    duplicate-item error was ever raised by either concurrent process or by this follow-up check.
  - **No unexpected `SecurityAgent` activity:** the same three pre-existing `_securityagent` processes
    (PIDs 36706/36715/3095, all started before this test) were present, unchanged, before, during, and
    after — no new `SecurityAgent` process appeared.
  - **One incidental, already-documented finding, not a new issue:** a separate `verify_accessibility()`
    check (not part of this test's own pass criteria) raised `accessibility_attribute_missing` — this is
    the exact, already-recorded §30.1–3/§29 legacy-keychain limitation (no `pdmn` key returned), unrelated
    to concurrent-creation race safety, which is what this test actually measures.
  - **Cleanup confirmation:** the disposable item was deleted via the production `baseQuery`-based delete
    path; a subsequent `retrieve()` raised `KEKNotFound`, confirming absence.
- **Evidence required:** both processes' own logs/output, timing of each process's create/retrieve calls,
  Keychain item count after both complete, byte comparison between the two processes' returned keys,
  cleanup confirmation (`KEKNotFound` post-delete). **All satisfied, recorded above.**
- **Pass/fail: PASS.**
- **Prior evidence:** none at the time this test was added — this was its first execution, distinct from
  C14-01's own earlier PASS, which only ever exercised sequential calls within a single process, never
  genuinely concurrent independent processes.

### C14-02 — Keychain persistence

- **C14-02a (fresh-process retrieval):**
  - **Preconditions:** item from C14-01 present.
  - **Procedure:** call retrieval again, in a fresh process.
  - **Expected result:** same bytes returned; no new item created; no prompt appears.
  - **Actual result:** PENDING. **Evidence required:** byte comparison, item-count check, process log.
  - **Pass/fail:** PENDING. **Prior evidence:** D9 row 2 — **PASS**.
- **C14-02b (persistence across reboot):**
  - **Preconditions:** a real, disposable LaunchAgent created for this experiment only; a disposable
    Keychain item present.
  - **Procedure:** reboot the machine, log in interactively, confirm whether the LaunchAgent's own process
    can retrieve the KEK.
  - **Expected result — two DISTINCT, separately-scored outcomes, never merged into one pass/fail:**
    - **Availability success:** retrieval actually succeeds, with no GUI prompt, in this operating
      condition — i.e. the KEK is genuinely usable by an unattended process after a reboot.
    - **Fail-safe success:** retrieval does NOT succeed, but fails cleanly into the documented
      `needs_reauth` path — no hang, no crash, no silent plaintext fallback.
    - A hang, a crash, or a silent plaintext fallback is a FAIL regardless of which of the above was being
      attempted.
    - **Fail-safe success alone does not establish Criterion 14 acceptance.** Criterion 14 asks whether
      the KEK-storage mechanism is "confirmed appropriate" for real use on this machine — a mechanism that
      only ever fails safely, and never actually makes the KEK available after a reboot, has not
      demonstrated that it is appropriate for an unattended deployment; it has only demonstrated that it
      does not fail dangerously. **Which outcome actually occurred, and whether that specific outcome is
      acceptable for the pilot, both require an explicit owner decision** — this test plan does not
      pre-decide either answer, and a fail-safe result must not be silently treated as equivalent to an
      availability success when this row is reported.
  - **Actual result:** PENDING — record which of the two outcomes above actually occurred, not just
    "pass"/"fail". **Evidence required:** LaunchAgent log, timing, OSStatus if any failure, and an explicit
    statement of which outcome (availability vs. fail-safe) was observed.
  - **Pass/fail:** PENDING. **Prior evidence:** D9 row 6 — **DEFERRED** (physical access required).
- **C14-02c (persistence without an active GUI session):**
  - **Preconditions:** LaunchAgent from C14-02b still loaded and already running (started by an earlier
    login, not freshly started by this step).
  - **Procedure:** log out of the GUI session entirely (not just lock the screen) while the service is
    expected to keep running; attempt retrieval.
  - **Expected result:** the same two distinct outcomes as C14-02b (availability success vs. fail-safe
    success), scored and reported the same way — **fail-safe success alone does not establish Criterion 14
    acceptance here either**, and which outcome occurred, plus whether it's acceptable for the pilot, both
    require the same explicit owner decision called out above (this may be the same decision as C14-02b's,
    or a distinct one, depending on what the owner actually rules — not assumed here).
  - **Actual result:** PENDING — record the specific outcome, same as C14-02b. **Evidence required:** same
    as C14-02b.
  - **Pass/fail:** PENDING. **Prior evidence:** D9 "No active GUI session" row — **DEFERRED**.

### C14-03 — Credential encryption

- **Preconditions:** a real, disposable KEK present (from C14-01); a disposable plaintext secret.
- **Procedure:** `generate_dek()` → `encrypt_credential(dek, plaintext, connector_id, credential_type,
  version)` → `wrap_dek(kek, dek, credential_id)`, using the real Keychain-backed KEK, not a mock.
- **Expected result:** ciphertext/nonce produced; wrapped DEK produced; no exception; no plaintext or key
  material logged anywhere.
- **Actual result:** PENDING.
- **Evidence required:** confirmation the encryption call completed, byte lengths only (never raw
  ciphertext/plaintext) in any report.
- **Pass/fail:** PENDING.
- **Prior evidence:** mocked round-trip — `test_round_trip_encrypt_decrypt_credential` (PASS, deterministic,
  not a real-Keychain run). Real-KEK-backed equivalent exercised incidentally during D9 rows 8/9's own setup
  (both PASS) — not a dedicated, standalone run of this exact test ID.

### C14-04 — Credential decryption

- **Preconditions:** output of C14-03 present; the same real KEK still retrievable.
- **Procedure:** `unwrap_dek(kek, wrapped_dek, dek_nonce, credential_id)` → `decrypt_credential(dek,
  ciphertext, nonce, connector_id, credential_type, version)`.
- **Expected result:** recovered plaintext byte-identical to the original; no exception.
- **Actual result:** PENDING.
- **Evidence required:** boolean equality confirmation only (never print the plaintext itself).
- **Pass/fail:** PENDING.
- **Prior evidence:** mocked round-trip (same test as C14-03). Real-KEK-backed decrypt exercised in D9
  row 9 (post-rotation decrypt under the new KEK, PASS) and D9 row 8 (sanity decrypt before deletion, PASS)
  — both confirm the mechanism works end-to-end, neither is a dedicated standalone run of this exact ID.

### C14-05 — Application restart and recovery

- **Preconditions:** a real, disposable backend process (not the real staging process) running against a
  disposable Keychain item.
- **Procedure:** kill and restart the real (disposable) backend process while the Keychain item exists;
  retrieve before and after.
- **Expected result:** retrieval succeeds identically post-restart; confirms no hidden in-memory-only
  caching.
- **Actual result:** PENDING.
- **Evidence required:** PID before/after, byte/hash comparison, confirmation the real staging process
  (PID 72930 at time of writing) was untouched.
- **Pass/fail:** PENDING.
- **Prior evidence:** D9 "Process restart" row — **PASS** (§32.1; isolated disposable backend, hash-
  identical before/after, PID 72930 confirmed untouched throughout).

### C14-06 — Keychain access denial (locked Keychain)

- **Preconditions:** a disposable Keychain item present; interactive session.
- **Procedure:** deliberately lock the login keychain (`security lock-keychain`) while the item exists,
  attempt retrieval, then unlock and retry.
- **Expected result:** locked attempt fails safely into the documented path (no crash, no hang); post-
  unlock retry succeeds.
- **Actual result:** PENDING.
- **Evidence required:** timing, any OSStatus/error code, confirmation no SecurityAgent prompt hung
  indefinitely.
- **Pass/fail:** PENDING.
- **Prior evidence:** D9 row 7 — **DEFERRED**. Note (§31.1/§32 corrections): locking the primary login
  keychain affects every other application on the session; running this for real requires either accepting
  that disruption or a dedicated, isolated test-user session — neither has been authorized or built as of
  this plan.

### C14-07 — Missing KEK

- **Preconditions:** a disposable KEK + disposable credential wrapped under it, both present.
- **Procedure:** delete the real test KEK item, attempt to decrypt the credential whose DEK was wrapped
  under it (`decrypt_credential_for_internal_use`).
- **Expected result:** fails into `needs_reauth`; no new KEK silently created; error signature matches the
  confirmed `errSecItemNotFound` (OSStatus -25300, §21.3's exit-44 CLI-convention equivalent).
- **Actual result:** PENDING.
- **Evidence required:** credential status before/after, raw OSStatus from the helper's own JSON response,
  confirmation no new item was created.
- **Pass/fail:** PENDING.
- **Prior evidence:** D9 row 8 — **PASS** (full procedure run: create → sanity-decrypt → delete →
  `needs_reauth` confirmed → OSStatus -25300 confirmed → no silent recreation confirmed).

### C14-08 — Invalid or corrupted encrypted credentials

- **Preconditions:** a valid encrypted credential document exists (real or mongomock).
- **Procedure:** independently mutate one byte of `ciphertext`, `nonce`, or `encrypted_dek` and attempt
  decrypt; separately, attempt decrypt against the wrong `connector_id`/`credential_type`/`version` (AAD
  mismatch).
- **Expected result:** `CredentialIntegrityError` (or the credential marked `needs_reauth`, per
  `_mark_needs_reauth`); never a silent, incorrect plaintext.
- **Actual result:** PENDING.
- **Evidence required:** exception type/message, credential status after.
- **Pass/fail:** PENDING.
- **Prior evidence:** fully covered by mocked, deterministic tests — `test_tampered_ciphertext_is_rejected`,
  `test_tampered_nonce_is_rejected`, `test_wrapped_dek_tampering_is_rejected`,
  `test_ciphertext_cannot_be_moved_to_a_different_connector`,
  `test_ciphertext_cannot_be_relabeled_to_a_different_credential_type`,
  `test_stale_ciphertext_cannot_be_replayed_after_a_version_bump`,
  `test_corrupted_credential_marks_needs_reauth` — all PASS. **This category does not need a real-machine
  run**: AES-GCM's authenticated-encryption tamper-detection is a deterministic cryptographic property, not
  session/OS-state-dependent — the existing mocked coverage is sufficient evidence on its own merits,
  distinct from Criterion 14's own Keychain-specific gate.

### C14-09 — Incorrect or unavailable Keychain configuration

- **Preconditions:** varies per case (see below).
- **Procedure:** (a) point `SwiftKeychainKEKStore` at a nonexistent service/account — expect `KEKNotFound`;
  (b) simulate `errSecAuthFailed`/`errSecInteractionNotAllowed` from the helper — expect `KEKAccessError`;
  (c) simulate a subprocess timeout (helper hangs) — expect `KEKAuthorizationTimeout`, never an unbounded
  retry.
- **Expected result:** each case fails into its own distinct, documented exception type; no case is folded
  into another; no case silently succeeds.
- **Actual result:** PENDING.
- **Evidence required:** exception type per case, confirmation of exactly one subprocess call for the
  timeout case (no retry).
- **Pass/fail:** PENDING.
- **Prior evidence:** (a)/(b) covered by mocked tests `test_swift_store_missing_kek_maps_to_kek_not_found`,
  `test_swift_store_locked_or_interaction_required_maps_to_access_error`,
  `test_swift_store_auth_failed_maps_to_access_error` — PASS. (c) covered by
  `test_swift_store_run_timeout_raises_kek_authorization_timeout` and
  `test_subprocess_timeout_mechanism_actually_terminates_the_child_process` — PASS. The real-machine
  equivalent of (a) was additionally confirmed live in D9 row 8 (OSStatus -25300 for a genuinely deleted
  item) — PASS.

### C14-10 — Security and logging behaviour

- **Preconditions:** none beyond a working test environment.
- **Procedure:** (a) source-level check that the Swift helper never fabricates a bogus "unknown" success
  value (the historical `'?? "unknown"'` bug); (b) source-level check that no temp file is ever used to pass
  secret material; (c) confirm no automated test or manual probe in this project has ever printed raw key
  or credential bytes to a log, report, or terminal (spot-checked, not exhaustively re-run here).
- **Expected result:** all three hold.
- **Actual result:** PENDING.
- **Evidence required:** the specific assertions in the cited tests; a manual grep sweep of prior probe
  transcripts for raw secret material (none found in any prior session record reviewed to date).
- **Pass/fail:** PENDING.
- **Prior evidence:** `test_keychain_helper_source_never_fabricates_unknown_as_a_successful_verify_result`,
  `test_credentials_module_never_uses_a_temp_file` — PASS. **Open item, not closed by this category:**
  whether the accessibility attribute itself is enforceable/observable is Criterion 14's own core question
  (C14-02b/02c/06 above) — logging hygiene being clean does not substitute for that.

## 4. Summary — what's actually outstanding

13 individual test rows total, across 10 original categories plus the newly-added C14-01b: 01, 01b, 02a,
02b, 02c, 03, 04, 05, 06, 07, 08, 09, 10. **10 of the 13 rows now have some form of evidence; 3 remain
DEFERRED.** Reconciled precisely, by evidence type — never blended into one undifferentiated "PASS" count:

- **Dedicated real-Keychain evidence, standalone run of this exact row's own procedure (5 rows)**: **01**,
  **01b** (concurrent KEK creation — executed 2026-12-15, PASS, this document's own §C14-01b), **02a**,
  **05**, **07**.
- **Incidental real-KEK evidence (2 rows)** — a real Keychain-backed KEK was used, but only as a means to
  test something else (D9 rows 8/9's own setup steps), never as a dedicated, standalone run of this row's
  exact procedure under its own disposable identifier: **03**, **04**.
- **Existing mocked test evidence only, sufficient on its own merits, no real-machine run needed or
  performed (3 rows)** — their properties are deterministic/cryptographic or purely code-path-shaped, not
  session-state-dependent: **08**, **09**, **10**.
- **DEFERRED, no evidence of any kind yet, physical Mac access required (3 rows):** **02b**
  (reboot/LaunchAgent), **02c** (no active GUI session), **06** (locked Keychain) — the same three rows
  already named in §32.1/§32.2 as blocking Criterion 14, not new findings.

**This plan adds no new blocker and does not inflate what prior evidence actually shows** — a row with
only incidental or mocked evidence is not reclassified as dedicated real-machine evidence anywhere above.
**C14-01b's PASS, like every other row's evidence in this document, is a mechanical/race-safety result —
it does not touch, and does not advance, Criterion 14's own accessibility-enforcement question.**

**Update 2026-12-28.** The owner decided Option A on the D10-relationship question this section used to
describe as open (`P3_2_4_D10_CRITERION_14_OWNER_DECISION_RECORD.md` §6–§7;
`phase3_2_implementation_plan.md` §32.2's own dated update). **C14-02b, C14-02c, and C14-06 remain exactly
as recorded above: DEFERRED, not executed, not scored PASS or FAIL.** What changes is only this: within
D10's approved local-pilot scope, these three rows are **no longer required to close Criterion 14** —
their DEFERRED status is accepted as a bounded residual risk for that scope, not reinterpreted as a
passing result. Outside that scope, or on any of D10 §30.12's own reassessment triggers, they revert to
being required again, under the same pass/fail criteria recorded for each row above, unchanged. C14-01b's
own PASS is unaffected by this update and remains, as already stated above, a mechanical/race-safety
result only — it is not, and has never been, evidence toward the accessibility-enforcement question this
update resolves for a bounded scope.

## 5. What this plan does not do

Does not execute any test. Does not claim P3.2.4 or Criterion 14 acceptance. Does not change Criterion 14
or 15's wording or status. Does not start OAuth Stage 2 or P3.2.6. Does not access, print, or expose any
real credential or key material (no real command was run to produce this document; all evidence above is
either cited from already-existing, already-recorded prior results, or inspected directly from source
code, never executed against the real `KEK_SERVICE`/`KEK_ACCOUNT`).
