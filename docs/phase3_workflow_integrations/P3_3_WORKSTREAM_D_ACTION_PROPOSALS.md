# P3.3 Workstream D — Jira ActionProposal Generation

**Status: reconstructed 2026-12-31 after an unrelated environment event wiped the uncommitted worktree
(`/tmp` was cleared; nothing here had ever been committed). Rebuilt from this engagement's own conversation
record, INCLUDING the post-review evidence-shape correction described below, and re-verified in full,
byte-identical to the pre-loss implementation.** Owner review previously passed for this workstream (with
the correction applied) prior to the data loss.

## Post-review correction (originally applied 2026-12-30, preserved in this reconstruction)

The original implementation read a nonexistent `evidence_seqs` field off the stored action item. The real
stored shape (`intelligence._validate_claim`'s output) is `evidence: [{seq, text, created_at}, ...]` — the
raw `evidence_seqs` list the LLM proposes is consumed and discarded at generation time. Fixed via a
`_evidence_seqs()` helper that reads the real `evidence` field; both call sites in `action_proposals.py` use
it. This fix is present in this reconstruction from the start — it was never re-introduced as a bug.

## Architecture

`app/action_proposals.py` implements stage 2 only of the six-stage external-action safety architecture
(ADR-003). Pure transformation: no side effect, no external call. Every proposal is created
`pending_approval`; `approving_user_id`, `approved_at`, `external_provider_reference`, `result_detail` are
always `None`.

Mapping (ADR-005, create-only, 1:1): `task`→`summary` (mandatory), `status=="open"` required, `due_date`→
`duedate` if present, `owner`→`suggested_owner` (never `assignee`), `project_key`/`issue_type` required
caller-supplied (no stored defaults), `priority`/`labels` optional caller-supplied.

Idempotency: unique index on `(artifact_id, artifact_version, action_item_index)` + atomic
`$setOnInsert` upsert — a repeat call, even with different target values, returns the original unchanged.

## Files

- `app/action_proposals.py` (new)
- `app/routers/action_proposals.py` (new)
- `app/db.py` (+2 indexes)
- `app/main.py` (+1 import, +1 router registration)
- `tests/test_action_proposals.py` (new, 35 tests)

## Test results (this reconstruction)

`pytest tests/test_action_proposals.py` → **35 passed.** Covers mapping (valid, missing task/owner/
due_date/project/issue-type, unsupported status, exact payload, evidence preservation, non-Jira-connector
rejection), source integrity, idempotency (repeat, payload-immutability-on-repeat, real concurrent race,
newer version, correction, duplicate content at different indices), lifecycle (always pending_approval,
static no-transition proof), security (unowned session, cross-user, cross-workspace, invalid id, revoked
connector, no-credential), external-write prevention (behavioral + static), and five router-level tests.

## Known limitations

No owner-to-Jira-assignee resolution. No stored default Jira project/issue-type configuration. A correction
made after a proposal exists for that version does not update the existing proposal (disclosed consequence
of existing version semantics, not a new policy).
