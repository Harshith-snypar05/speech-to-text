"""Connector ownership and permission model (Phase 3.2.3): who owns an external-service connection
(personal or shared-workspace) and who may view/use/configure/revoke it or its permission grants. Builds on
the already-accepted P3.2.1 (app/workspaces.py::resolve_workspace_identity) and P3.2.2 (require_role,
add_member/remove_member) layers -- neither is reopened or redesigned here; both are imported and reused
exactly as they stand.

Owner-approved decisions this module implements (docs/phase3_workflow_integrations/phase3_2_implementation_
plan.md SS20.13, all OWNER APPROVED 2026-12-12 except D3):

  D1  Multiple connectors are allowed for the same provider under the same owner. No uniqueness constraint
      exists on (owner_canonical, provider) -- see db.py::ensure_indexes' own comment on this.
  D2  Removing a workspace member automatically deletes that member's own USER-SPECIFIC
      `connector_permissions` grants in that workspace (role-based grants are untouched). Implemented as
      `remove_member_and_invalidate_connector_grants`, which CALLS app/workspaces.py::remove_member
      unmodified -- it does not redefine or reopen it.
  D4  The connector ownership/permission HTTP API ships in this milestone (see app/routers/connectors.py).
  D5  `granted_action_types` is an explicit, allowlisted taxonomy: read/create/update/delete/privileged.
      "privileged" is never delegable to a Member via any grant, structurally, regardless of role.

D3 (workspace-deletion's effect on its connectors) remains BLOCKED on P3.1 SS17 item 7 and is NOT addressed
here -- no workspace-deletion code exists anywhere in this repository for this module to react to.

Ownership (D1/SS20.3): a connector belongs to exactly one owner, using the SAME typed personal/shared
identity app/workspaces.py already resolves -- `owner_canonical` is literally `WorkspaceIdentity.canonical`,
never a second, incompatible scheme. Ownership is immutable: nothing in this module ever changes a
connector's `owner_canonical`/`owner_kind`/`owner_workspace_id`/`owner_user_id` after creation.
`connected_by_user_id` is recorded separately and is pure provenance -- it is never read by any
authorization check here (see `resolve_connector_owner_identity`'s own docstring).

Explicitly NOT built here (P3.2.4/P3.2.5/P3.2.6, all excluded from this milestone): any OAuth flow, token
exchange/refresh, or encrypted credential storage. Every connector created by this module starts and stays
`"needs_reauth"` -- nothing in this codebase can ever move it to `"active"` yet, by design.
"""
from __future__ import annotations

import logging
import time
from typing import Any

from bson import ObjectId
from bson.errors import InvalidId
from pymongo.errors import DuplicateKeyError  # noqa: F401 -- re-exported for callers matching add_member's own uncaught-duplicate convention

from . import credentials
from .workspaces import WorkspaceAccessDenied, WorkspaceIdentity, remove_member, require_role

log = logging.getLogger("scriptliv.workspaces")

# D5 (OWNER APPROVED 2026-12-12): the full taxonomy, and the subset a Member may ever be granted.
# "privileged" exists as a reserved category for a future provider's unusually sensitive capability -- it is
# never delegable to a Member via any grant, structurally, not just by omission from this set.
ACTION_CATEGORIES = frozenset({"read", "create", "update", "delete", "privileged"})
_MEMBER_GRANTABLE_ACTION_CATEGORIES = ACTION_CATEGORIES - {"privileged"}
# "owner"/"admin" are never grantable via ConnectorPermission -- they need no explicit grant (SS20.4): an
# Owner/Admin's access is role-based, unconditional, and would make a grant naming them a meaningless no-op.
_GRANTEE_ROLES = frozenset({"member", "viewer"})


class ConnectorNotFound(Exception):
    """Raised when a connector_id does not resolve to a real, persisted document, OR resolves but the
    caller is not authorized for its owning identity. Both cases are deliberately indistinguishable to the
    caller -- same convention as app/workspaces.py's WorkspaceNotFound/WorkspaceAccessDenied pair (SS18.1),
    extended one hop to connectors (SS20.6)."""


class ConnectorGrantInvalid(Exception):
    """Raised by grant_permission for a malformed or disallowed grant: an ungrantable grantee_role (anything
    other than "member"/"viewer"), a missing/contradictory grantee_kind pairing, or a granted_action_types
    entry outside _MEMBER_GRANTABLE_ACTION_CATEGORIES (most importantly: "privileged", D5's own non-
    negotiable rule). A caller/validation error, not a data-consistency concern -- distinct from
    DuplicateKeyError, which is raised uncaught for a genuine repeat grant."""


def create_connector(db, identity: WorkspaceIdentity, provider: str, connected_by_user_id: str,
                      display_name: str | None = None) -> dict:
    """Register a new connector owned by `identity` (personal or shared). Ownership comes ONLY from the
    already-resolved `WorkspaceIdentity` -- never a client-supplied owner field; this is the ownership-
    spoofing/IDOR defense at the point of creation. `connected_by_user_id` is provenance only, stored
    separately from ownership and never read by any authorization check in this module (SS20.3).

    Starts and stays "needs_reauth": no OAuth flow exists in this milestone to ever move it to "active"
    (P3.2.5, excluded here, see this module's own top docstring).

    D1 (OWNER APPROVED 2026-12-12): multiple connectors for the same provider under the same owner are
    allowed by design -- no uniqueness check is performed here, and no unique index exists for it
    (db.py::ensure_indexes).
    """
    doc = {
        "owner_canonical": identity.canonical,
        "owner_kind": identity.kind,
        "owner_workspace_id": identity.workspace_doc_id,
        "owner_user_id": identity.user_id if identity.is_personal else None,
        "provider": provider,
        "display_name": display_name or provider,
        "connected_by_user_id": connected_by_user_id,
        "status": "needs_reauth",
        "created_at": time.time(),
        "revoked_at": None,
    }
    doc["_id"] = db.connectors.insert_one(doc).inserted_id
    return doc


def list_connectors_for_identity(db, identity: WorkspaceIdentity) -> list[dict]:
    """Every connector owned by `identity`, scoped strictly by its own `owner_canonical` -- never a broader
    scan, never another identity's connectors."""
    return list(db.connectors.find({"owner_canonical": identity.canonical}))


def resolve_connector_owner_identity(caller_user_id: str, connector: dict) -> WorkspaceIdentity:
    """Reconstructs the WorkspaceIdentity to authorize `caller_user_id` against for `connector`, derived
    from the connector's OWN persisted ownership fields -- never from a client-supplied workspace_id (the
    IDOR defense SS20.6 specifies for every connector-by-id lookup).

    `caller_user_id` is the CURRENTLY authenticated caller (from deps.current_user), required because
    `WorkspaceIdentity.user_id` always means "who is asking", not anything about the connector's own stored
    owner -- a SHARED connector's identity must carry the real caller's id so require_role checks the
    CALLER's real membership in that workspace, not anyone else's.

    Critical, deliberate check for a PERSONAL connector: require_role's personal branch trusts
    `identity.is_personal` unconditionally (by design, since resolve_workspace_identity only ever
    constructs a personal identity FROM an already-authenticated caller's own id -- it never looks one up by
    id). That invariant does NOT hold automatically here, because this function builds an identity from a
    connector document, not from a fresh auth check. If `caller_user_id` does not match the connector's own
    `owner_user_id`, this raises ConnectorNotFound itself, BEFORE constructing any personal identity --
    never trusting require_role to catch a mismatch it is structurally unable to detect for personal
    identities. Skipping this check would be a complete cross-user authorization bypass for every personal
    connector; it is tested explicitly (test_connectors.py).
    """
    if connector["owner_kind"] == "personal":
        if connector["owner_user_id"] != caller_user_id:
            raise ConnectorNotFound(str(connector.get("_id")))
        return WorkspaceIdentity(kind="personal", user_id=caller_user_id, workspace_doc_id=None,
                                  canonical=connector["owner_canonical"])
    return WorkspaceIdentity(kind="shared", user_id=caller_user_id, workspace_doc_id=connector["owner_workspace_id"],
                              canonical=connector["owner_canonical"])


def get_connector_for_caller(db, caller_user_id: str, connector_id: str, min_role: str) -> dict:
    """The one safe way to look up a connector by id and authorize the caller against it -- every router
    handler must use this, never `db.connectors.find_one` directly. Raises ConnectorNotFound for a malformed
    id, a nonexistent connector, or an unauthorized caller -- all three indistinguishable (SS18.1/SS20.6)."""
    try:
        oid = ObjectId(connector_id)
    except (InvalidId, TypeError):
        raise ConnectorNotFound(connector_id)
    connector = db.connectors.find_one({"_id": oid})
    if connector is None:
        raise ConnectorNotFound(connector_id)
    identity = resolve_connector_owner_identity(caller_user_id, connector)
    try:
        require_role(db, identity, min_role)
    except WorkspaceAccessDenied:
        raise ConnectorNotFound(connector_id)
    return connector


def can_use_connector(db, caller_user_id: str, connector: dict, action_type: str) -> bool:
    """Data-layer primitive for P3.3/P3.4 to call later (no HTTP route exists for this in P3.2.3, see
    app/routers/connectors.py's own docstring) -- whether `caller_user_id` may use `connector` right now for
    `action_type`.

    Role alone governs for Owner/Admin: blanket access, no grant needed (SS20.4 -- requiring one would be
    redundant with the configuration permission they already hold). A Member additionally needs a live
    `connector_permissions` grant naming either their role or their own user_id, covering this exact
    `action_type`. A Viewer never. "privileged" is never usable via any grant regardless of role (D5) --
    only Owner/Admin's own blanket access can ever satisfy it. An `action_type` outside ACTION_CATEGORIES
    is rejected (returns False), never silently treated as allowed -- this IS the "reject unknown action
    types by default" / "no permissive fallback" requirement, enforced at the one place every future caller
    of this function is routed through.
    """
    if action_type not in ACTION_CATEGORIES:
        return False
    try:
        identity = resolve_connector_owner_identity(caller_user_id, connector)
        membership = require_role(db, identity, "viewer")
    except (ConnectorNotFound, WorkspaceAccessDenied):
        return False
    role = membership["role"]
    if role in ("owner", "admin"):
        return True
    if role != "member" or action_type == "privileged":
        return False
    grant = db.connector_permissions.find_one({
        "connector_id": connector["_id"],
        "$or": [{"grantee_kind": "role", "grantee_role": "member"},
                {"grantee_kind": "user", "grantee_user_id": caller_user_id}],
    })
    return bool(grant) and action_type in grant.get("granted_action_types", [])


def grant_permission(db, connector_id: ObjectId, grantee_kind: str, grantee_role: str | None,
                      grantee_user_id: str | None, granted_action_types: list[str],
                      granted_by_user_id: str) -> dict:
    """Create a `connector_permissions` grant. `grantee_role`, if the grant names a role, must be "member"
    or "viewer" only (_GRANTEE_ROLES) -- "owner"/"admin" are never grantable (SS20.4). Every entry in
    `granted_action_types` must be in _MEMBER_GRANTABLE_ACTION_CATEGORIES -- "privileged" may never appear
    (D5, non-negotiable). Raises ConnectorGrantInvalid for any of these, never silently drops or narrows an
    invalid request.

    Raises DuplicateKeyError, UNCAUGHT, for a repeat grant on the same (connector_id, grantee) pair -- same
    "fail loudly, not silently" discipline as app/workspaces.py::add_member's own duplicate handling.
    """
    if grantee_kind not in ("role", "user"):
        raise ConnectorGrantInvalid(f"grantee_kind must be 'role' or 'user', got {grantee_kind!r}")
    if grantee_kind == "role":
        if grantee_role not in _GRANTEE_ROLES:
            raise ConnectorGrantInvalid(f"grantee_role must be one of {sorted(_GRANTEE_ROLES)}, got {grantee_role!r}")
        grantee_user_id = None
    else:
        if not grantee_user_id:
            raise ConnectorGrantInvalid("grantee_user_id is required when grantee_kind is 'user'")
        grantee_role = None
    bad = set(granted_action_types) - _MEMBER_GRANTABLE_ACTION_CATEGORIES
    if bad:
        raise ConnectorGrantInvalid(f"granted_action_types contains ungrantable categories: {sorted(bad)}")
    doc: dict[str, Any] = {
        "connector_id": connector_id, "grantee_kind": grantee_kind, "grantee_role": grantee_role,
        "grantee_user_id": grantee_user_id, "granted_action_types": list(granted_action_types),
        "granted_by_user_id": granted_by_user_id, "created_at": time.time(),
    }
    doc["_id"] = db.connector_permissions.insert_one(doc).inserted_id
    return doc


def revoke_permission(db, connector_id: ObjectId, permission_id: ObjectId) -> bool:
    """Delete one grant, scoped to its own connector_id -- a permission_id from a DIFFERENT connector can
    never be deleted through the wrong connector_id in the URL (IDOR prevention for the sub-resource).
    Returns True if removed, False if no matching grant existed (idempotent no-op)."""
    result = db.connector_permissions.delete_many({"_id": permission_id, "connector_id": connector_id})
    return result.deleted_count > 0


def revoke_connector(db, connector: dict) -> None:
    """Revoke `connector`: sets status to "revoked" and deletes its own `connector_permissions` rows (its
    own child records, never unrelated workspace data -- distinct from the forbidden membership-removal
    cascade, P3.1 SS4). Also deletes any `connector_credentials` rows (P3.2.4, the extension this
    function's own docstring already anticipated -- P3.1 SS11's approved "revocation deletes the encrypted
    credential immediately, irreversibly" rule, called through `app.credentials.delete_credentials_for_
    connector`, not reimplemented here)."""
    db.connectors.update_one({"_id": connector["_id"]}, {"$set": {"status": "revoked", "revoked_at": time.time()}})
    db.connector_permissions.delete_many({"connector_id": connector["_id"]})
    credentials.delete_credentials_for_connector(db, connector["_id"])


def update_display_name(db, connector: dict, display_name: str) -> None:
    """The one configuration field this milestone actually has a decided meaning for (SS20.13.1's own D1
    analysis) -- purely cosmetic, never used in any authorization or uniqueness check. No other connector
    configuration field exists yet; see app/routers/connectors.py's own note on why PATCH's body is scoped
    to only this field in P3.2.3."""
    db.connectors.update_one({"_id": connector["_id"]}, {"$set": {"display_name": display_name}})


# --- D2 (OWNER APPROVED 2026-12-12): dangling-grant cleanup on member removal ----------------------------

def invalidate_connector_grants_for_member(db, workspace_id: ObjectId, user_id: str) -> int:
    """Delete every USER-SPECIFIC `connector_permissions` grant naming `user_id`, on any connector owned by
    `workspace_id` -- scoped to the exact (workspace_id, user_id) pair, per the approved plan. Role-based
    grants are untouched (they name a role, not a person, so removing one person changes nothing about
    them). Connector ownership and the connector documents themselves are never touched.

    Idempotent: calling this again after the grants are already gone deletes 0 more and never raises for
    that reason -- repeated cleanup is safe by construction (a plain delete_many on an already-empty match
    set). Returns the count actually deleted, for test/observability purposes only.
    """
    connector_ids = [c["_id"] for c in db.connectors.find({"owner_workspace_id": workspace_id}, {"_id": 1})]
    if not connector_ids:
        return 0
    result = db.connector_permissions.delete_many(
        {"connector_id": {"$in": connector_ids}, "grantee_kind": "user", "grantee_user_id": user_id})
    return result.deleted_count


def remove_member_and_invalidate_connector_grants(db, workspace_id: ObjectId, user_id: str, remover_role: str) -> bool:
    """D2 (OWNER APPROVED 2026-12-12): composes the UNMODIFIED, already-accepted
    app/workspaces.py::remove_member with connector-grant cleanup. This function CALLS remove_member; it
    does not redefine, wrap its internals, or change any of its own behavior -- P3.2.2 is not reopened.
    Returns remove_member's own result, unchanged.

    Ordering (per the approved plan, "perform cleanup only after membership removal has been confirmed
    successful"): cleanup runs ONLY after remove_member returns True without raising. If remove_member
    raises (WorkspaceOwnerRemovalRefused / WorkspaceRemovalNotAllowed) or returns False (nothing was a
    member to remove), cleanup is skipped entirely -- there is nothing confirmed removed to clean up after,
    and a raise propagates to the caller exactly as remove_member's own contract already specifies.

    Failure behavior: if cleanup itself fails (e.g. a transient database error) AFTER membership removal
    already succeeded, membership removal is NOT undone -- there is no mechanism anywhere in this codebase
    to "restore" an already-committed membership removal, and inventing one here would be a worse, novel
    risk than a lingering grant. The failure is logged (workspace_id, user_id, and the exception TYPE only
    -- never any grant content, token, or credential data, none of which exists on a ConnectorPermission
    anyway) so an operator can re-run invalidate_connector_grants_for_member for this exact pair later; that
    function's own idempotency (above) makes such a retry always safe. This function itself does not raise
    on a cleanup failure: the membership-removal result it returns is still truthfully "removed", and a
    secondary hygiene step's failure must not turn an already-successful primary operation into an error
    response for the caller.
    """
    removed = remove_member(db, workspace_id, user_id, remover_role)
    if not removed:
        return removed
    try:
        invalidate_connector_grants_for_member(db, workspace_id, user_id)
    except Exception as e:
        log.error("connector_grant_cleanup_failed workspace_id=%s user_id=%s error=%s",
                   workspace_id, user_id, type(e).__name__)
    return removed
