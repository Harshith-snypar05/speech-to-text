"""P3.3 Workstream D (OWNER AUTHORIZED 2026-12-29) -- ActionProposal generation: stage 2 of the six-stage
external-action safety architecture (`phase3_1_architecture_and_decisions.md` SS9, ADR-003), and ONLY stage
2. Reads an existing `action_items` artifact entry, produces an `ActionProposal` (SS10's own canonical
entity -- not a replacement, not a generic "draft" model). Pure transformation: no side effect, no external
call, no issue ever created, updated, or deleted anywhere in this module.

Every proposal is created with `status = "pending_approval"` and NEVER transitions further by any code path
in this module -- stages 4 (permission validation), 5 (execution), and 6 (result recording) belong to
P3.4, not implemented here, not even partially. `approving_user_id`, `approved_at`,
`external_provider_reference`, and `result_detail` are always `None` -- there is no function in this module
that ever sets any of them to anything else.

Mapping (ADR-005, create-only, 1:1 action-item-to-issue): one `action_items` entry -> at most one
`ActionProposal`. Only `status == "open"` items are eligible (a done/cancelled item needs no new issue).
`task` is mandatory (maps to the Jira payload's `summary`) -- a missing/blank task is a validation error,
never silently substituted. `owner` is NEVER mapped to a Jira `assignee` -- there is no mechanism anywhere
in this codebase to reliably resolve a free-text owner name into a real Jira account id, and inventing a
guess would violate the owner's own explicit "do not invent Jira assignees" instruction; the owner string is
surfaced separately as `suggested_owner`, explicitly labeled as a field requiring human review before any
future execution. `due_date` is passed through to the payload's `duedate` field only if present, never
invented. `project_key`/`issue_type` are REQUIRED, caller-supplied arguments -- there is no stored or
default Jira project/issue-type configuration anywhere in this codebase; a missing value is a validation
error (`MissingJiraConfiguration`), never a guess. `priority`/`labels` are optional, caller-supplied only --
never derived from the action item itself (nothing in an action item's own schema implies a priority or
label).

Idempotency: a unique index on `(artifact_id, artifact_version, action_item_index)` plus an atomic
`find_one_and_update(..., upsert=True)` using `$setOnInsert` for every content field -- a SECOND call for
the same key, even with completely different `project_key`/`issue_type`/`priority`/`labels` arguments,
returns the ORIGINAL proposal UNCHANGED. This is deliberate, immutable-once-created behavior ("proposals
are facts about what was drafted, not transient UI state" -- SS10's own words), not an oversight. The
SEPARATE `idempotency_key` field (a random token, generated once at creation) is stored for P3.4's own
future use when it actually calls Jira -- it is unrelated to this module's own proposal-level
deduplication, which is enforced by the unique index instead.

A new artifact VERSION is never deduplicated against an older version's own proposal -- action items have
no identity that survives a regeneration (the LLM output is produced fresh each time); `artifact_version`
is part of the uniqueness key specifically so a later version's action item at the same index is treated as
a genuinely distinct source, never silently merged with an older one. A CORRECTION to an artifact's content
does not change its `version` number (existing, unmodified `intelligence.correct` behavior) -- so a
proposal generated before a correction is NOT automatically regenerated or updated after one; this is an
existing-semantics consequence, not a new policy invented here.

Evidence (POST-REVIEW CORRECTION, 2026-12-30, owner-authorized): the stored action item shape is
`intelligence._validate_claim`'s output -- `evidence`, a list of `{seq, text, created_at}` -- never a raw
`evidence_seqs` field, which does not survive into stored content (the LLM's own proposed `evidence_seqs`
is consumed and discarded at generation time). `_evidence_seqs()` below extracts the real seqs from the
real `evidence` field; this module never reads a nonexistent `evidence_seqs` key off an action item."""
from __future__ import annotations

import time
import uuid

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ReturnDocument

from . import connectors as conn
from . import intelligence

COLLECTION = "action_proposals"


class ActionProposalError(Exception):
    """Base class -- never raised directly."""


class ActionProposalNotFound(Exception):
    """Malformed id, nonexistent proposal, or unauthorized caller -- all three indistinguishable, same
    discipline as every other *NotFound exception in this codebase."""


class ActionItemNotFound(ActionProposalError):
    """No `action_items` artifact exists for this session, the requested version doesn't exist, or
    `action_item_index` is out of range for that version's content."""


class ActionItemNotEligible(ActionProposalError):
    """The action item's own `status` is not `"open"` -- a done/cancelled item needs no new Jira issue."""


class MissingRequiredField(ActionProposalError):
    """The action item's `task` field is empty or missing -- mandatory for the Jira `summary` field,
    never silently substituted."""


class MissingJiraConfiguration(ActionProposalError):
    """`project_key` or `issue_type` was not supplied -- there is no stored default anywhere in this
    codebase; this is always a caller error, never a guess."""


def _session_owned_by(db, session_id: str, user_id: str) -> dict | None:
    """Same convention `app/calendar_events.py::_session_owned_by` already uses -- replicated, not
    imported cross-module, same precedent as that module's own docstring explains."""
    return db.sessions.find_one({"session_id": session_id, "owner_id": user_id})


def _evidence_seqs(action_item: dict) -> list[int]:
    """The stored action item shape is `intelligence._validate_claim`'s output -- `evidence`, a list of
    `{seq, text, created_at}` (the raw `evidence_seqs` the LLM proposes is consumed and discarded at
    generation time; it never survives into stored content). This extracts just the seqs for this module's
    own provenance fields."""
    return [e["seq"] for e in (action_item.get("evidence") or [])]


def _resolve_action_item(db, session_id: str, artifact_version: int, action_item_index: int) -> tuple[dict, dict]:
    """Returns (artifact_doc, action_item_dict). Uses the version's CURRENT truth -- corrected content if a
    correction exists for that version, else the generated content -- the exact same resolution
    `intelligence.to_response`/`version_detail` already apply, reused here rather than re-derived."""
    doc = intelligence.get_artifact(db, session_id, "action_items")
    if doc is None:
        raise ActionItemNotFound(f"no action_items artifact for session_id={session_id}")
    version_doc = next((v for v in doc["versions"] if v["version"] == artifact_version), None)
    if version_doc is None:
        raise ActionItemNotFound(f"artifact_version={artifact_version} does not exist")
    correction = version_doc.get("correction")
    content = (correction or {}).get("content") if correction else version_doc.get("content")
    items = (content or {}).get("action_items") or []
    if action_item_index < 0 or action_item_index >= len(items):
        raise ActionItemNotFound(f"action_item_index={action_item_index} out of range")
    return doc, items[action_item_index]


def _build_payload(action_item: dict, artifact_id: ObjectId, artifact_version: int, project_key: str,
                    issue_type: str, priority: str | None, labels: list[str] | None) -> dict:
    """Pure function -- no database access. Builds the exact, local-only, NEVER-SENT Jira issue-creation
    payload shape. Every value is either source-derived (task, due_date, evidence citation),
    explicitly-approved-default (none exist for this mapping -- see module docstring), or an explicit
    caller-supplied value (project_key/issue_type/priority/labels) -- never invented."""
    fields = {
        "project": {"key": project_key},
        "issuetype": {"name": issue_type},
        "summary": action_item["task"],
        "description": (
            f"Source: ScriptLiv action item (artifact {artifact_id}, version {artifact_version}). "
            f"Evidence sequence(s): {_evidence_seqs(action_item)}."
        ),
    }
    if action_item.get("due_date"):
        fields["duedate"] = action_item["due_date"]
    if priority:
        fields["priority"] = {"name": priority}
    if labels:
        fields["labels"] = list(labels)
    return {"fields": fields}


def generate_action_proposal(db, caller_user_id: str, connector_id: str, session_id: str,
                              artifact_version: int, action_item_index: int,
                              project_key: str, issue_type: str,
                              priority: str | None = None, labels: list[str] | None = None) -> dict:
    """The one entry point. Always creates (or idempotently returns) a proposal with
    `status = "pending_approval"` -- there is no parameter, flag, or code path anywhere in this function
    that can produce any other status."""
    try:
        connector = conn.get_connector_for_caller(db, caller_user_id, connector_id, "admin")
    except conn.ConnectorNotFound:
        raise ActionProposalNotFound(f"connector_id={connector_id} not found or not authorized")
    if connector.get("provider") != "jira":
        raise MissingJiraConfiguration(f"connector_id={connector_id} is not a Jira connector")
    session = _session_owned_by(db, session_id, caller_user_id)
    if session is None:
        raise ActionProposalNotFound(f"session_id={session_id} not found or not owned by caller")
    if not project_key or not issue_type:
        raise MissingJiraConfiguration("project_key and issue_type are both required and were not supplied")

    artifact_doc, action_item = _resolve_action_item(db, session_id, artifact_version, action_item_index)
    if action_item.get("status") != "open":
        raise ActionItemNotEligible(f"action item status={action_item.get('status')!r} is not 'open'")
    if not action_item.get("task"):
        raise MissingRequiredField("action item has no task text")

    payload = _build_payload(action_item, artifact_doc["_id"], artifact_version, project_key, issue_type, priority, labels)
    now = time.time()
    doc = db[COLLECTION].find_one_and_update(
        {"artifact_id": artifact_doc["_id"], "artifact_version": artifact_version, "action_item_index": action_item_index},
        {"$setOnInsert": {
            "_id": ObjectId(),
            "session_id": session_id,
            "artifact_id": artifact_doc["_id"],
            "artifact_version": artifact_version,
            "action_item_index": action_item_index,
            "evidence_seqs": _evidence_seqs(action_item),
            "connector_id": connector["_id"],
            "destination": f"Jira project {project_key}",
            "operation": "create_issue",
            "payload": payload,
            "suggested_owner": action_item.get("owner"),  # NEVER the Jira `assignee` field -- see module docstring
            "requesting_user_id": caller_user_id,
            "approving_user_id": None,
            "approved_at": None,
            "status": "pending_approval",
            "external_provider_reference": None,
            "idempotency_key": str(uuid.uuid4()),
            "result_detail": None,
            "created_at": now, "updated_at": now,
        }},
        upsert=True, return_document=ReturnDocument.AFTER)
    return doc


def get_action_proposal_for_caller(db, caller_user_id: str, proposal_id: str) -> dict:
    """The one safe way to look up a proposal by id and authorize the caller against it -- mirrors
    `conn.get_connector_for_caller`'s own contract exactly. Authorization is NOT "knowing the id" -- it is
    re-checked against the proposal's own `connector_id` (admin-level, same as generation) every time."""
    try:
        oid = ObjectId(proposal_id)
    except (InvalidId, TypeError):
        raise ActionProposalNotFound(proposal_id)
    proposal = db[COLLECTION].find_one({"_id": oid})
    if proposal is None:
        raise ActionProposalNotFound(proposal_id)
    try:
        conn.get_connector_for_caller(db, caller_user_id, str(proposal["connector_id"]), "admin")
    except conn.ConnectorNotFound:
        raise ActionProposalNotFound(proposal_id)
    return proposal
