"""Workspace identity (Phase 3.2.1): the one addition every later Phase 3 connector/action milestone depends
on. Two workspace *kinds* exist side by side and must never be confused with each other:

  personal  -- implicit, derived from the authenticated user's own _id. No `workspaces` document is ever
              created for this kind; "resolving" it is a pure function of who is already signed in.
  shared    -- an explicit, persisted `workspaces` document with its own real ObjectId, created only when a
              user deliberately creates one (see create_shared_workspace).

A canonical, prefixed string (`WorkspaceIdentity.canonical`) is the only thing future authorization code
(P3.2.2+) should ever compare or store -- never a bare ObjectId or a bare user id, precisely so a personal
identity ("personal:<user_id>") can never collide with or be mistaken for a shared workspace's real _id
("shared:<workspace_id>"), even though both are ultimately 24-hex-character strings. See
docs/phase3_workflow_integrations/phase3_2_implementation_plan.md SS6/SS10 for the design this implements.

Zero migration: no existing collection (sessions, artifacts, qa_turns, feedback, subscriptions, usage_*) is
touched by this module. A personal workspace is never written to the database -- it is resolved in code,
every time, from the caller's own authenticated identity.

Phase 3.2.2 adds role-based authorization (`require_role`), member management (`add_member`,
`remove_member`), and listing (`list_memberships_for_user`) on top of the P3.2.1 identity layer above.
Owner-approved remediation (same milestone): granting or removing the Admin role is Owner-only; an Admin
may grant/remove Member or Viewer but not Admin (WorkspaceGrantNotAllowed / WorkspaceRemovalNotAllowed).
Still out of scope here, deliberately: any HTTP router (see app/routers/workspaces.py for that), connector
models (P3.2.3+), ownership transfer, and voluntary self-removal by a non-Admin member (neither is designed
yet -- see docs/phase3_workflow_integrations/phase3_2_implementation_plan.md SS18.4/SS18.6).
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Literal

from bson import ObjectId
from bson.errors import InvalidId
from pymongo.errors import DuplicateKeyError


class WorkspaceNotFound(Exception):
    """Raised when an explicitly-requested shared workspace id does not resolve to a real, persisted
    document. Covers "never existed", "malformed id", and "existed once, deleted since" identically -- from
    the caller's point of view none of these should behave differently (fail closed, one error, no detail
    leak about which case it was)."""


class WorkspaceOwnerInvariantViolated(Exception):
    """Raised when a persisted membership exists for (workspace_id, user_id) but its role is not "owner".
    Never silently treated as success, and this helper never silently corrects it -- role management is
    not this module's job (see P3.2.2)."""


class WorkspaceStateUnverifiable(Exception):
    """Raised when an owner-membership write's true outcome cannot be confirmed (the insert raised AND the
    follow-up read to check what actually happened also raised, e.g. because the database itself is
    unavailable). Deliberately treated as neither success nor confirmed failure -- no compensating action
    is taken while the real state is unknown, since deleting a workspace whose membership write may have
    actually landed would be the wrong call just as often as not deleting it would be."""


class WorkspaceAccessDenied(Exception):
    """Raised when the caller is not a member of the resolved shared workspace, or is a member whose role
    does not satisfy the minimum required. Deliberately given the SAME externally-visible treatment as
    WorkspaceNotFound at the router layer (both map to a plain 404, see
    docs/phase3_workflow_integrations/phase3_2_implementation_plan.md SS18.1) -- kept as a distinct
    exception internally only so each case can be logged/tested precisely; a caller must never be able to
    tell "doesn't exist" apart from "exists, you're just not in it"."""


class WorkspaceOwnerRemovalRefused(Exception):
    """Raised by remove_member when the target is the workspace's Owner. There is no ownership-transfer
    mechanism yet (see the implementation plan's own open question on this), so removing the Owner would
    leave the workspace permanently ownerless -- refused outright, regardless of who is asking, not just
    for self-removal."""


class WorkspaceGrantNotAllowed(Exception):
    """Raised by add_member when the granter's own role lacks the authority to grant the requested role.
    Owner-approved policy (P3.2.2 remediation): only the Owner may grant the Admin role; an Admin may grant
    Member or Viewer but not Admin. Distinct from the plain ValueError add_member already raises for an
    ungrantable role shape (e.g. "owner") -- that is an input-shape concern, this is an authority concern."""


class WorkspaceRemovalNotAllowed(Exception):
    """Raised by remove_member when the remover's own role lacks the authority to remove the target's
    current role. Owner-approved policy (P3.2.2 remediation): only the Owner may remove an Admin; an Admin
    may remove a Member or Viewer. Distinct from WorkspaceOwnerRemovalRefused, which refuses removing the
    Owner outright regardless of who is asking -- this instead governs Admin-removes-Admin specifically."""


@dataclass(frozen=True)
class WorkspaceIdentity:
    """The one typed result future authorization code (P3.2.2+) should consume -- never a bare string.

    kind: "personal" or "shared".
    user_id: the resolving/calling user's own id (always set -- for "personal" it IS the workspace; for
        "shared" it's who asked, not necessarily anything about membership).
    workspace_doc_id: the real `workspaces._id` ObjectId for a shared identity; None for personal (no
        document exists for a personal workspace).
    canonical: the one string this identity would ever be serialized/compared as --
        "personal:<user_id>" or "shared:<workspace_id>". These two forms can never collide with each other
        or with a bare ObjectId string, by construction of the prefix.
    """
    kind: Literal["personal", "shared"]
    user_id: str
    workspace_doc_id: ObjectId | None
    canonical: str

    @property
    def is_personal(self) -> bool:
        return self.kind == "personal"


def _canonical_personal(user_id: str) -> str:
    return f"personal:{user_id}"


def _canonical_shared(workspace_id: str) -> str:
    return f"shared:{workspace_id}"


def resolve_workspace_identity(db, user: dict, requested_workspace_id: str | None) -> WorkspaceIdentity:
    """The one canonical resolution function every caller must use -- never re-implement this logic inline.

    `user` MUST be an already-authenticated server-side user document (e.g. straight from
    `deps.current_user`) -- this function never trusts a client-supplied user id for personal-workspace
    ownership; the only identity it will ever resolve a personal workspace FOR is the one already proven by
    auth.

    `requested_workspace_id` is the plain, client-supplied `workspaces._id` hex string if the caller asked
    for a specific shared workspace, or None/empty if they didn't -- which means "use my own personal
    workspace". This parameter is never itself a canonical "personal:"/"shared:" string; those only ever
    exist as this function's OWN output, never as something a client sends in. A client attempting to pass
    a canonical string (e.g. "personal:<someone-elses-id>") as `requested_workspace_id` is treated as an
    attempted shared-workspace lookup, fails ObjectId parsing, and is rejected via WorkspaceNotFound -- it
    can never be interpreted as an impersonation of another user's personal workspace, because personal
    identities are never looked up by id at all, only derived from `user` itself.

    Fails closed: an unknown or malformed `requested_workspace_id` raises WorkspaceNotFound rather than
    silently falling back to the personal workspace -- a caller who explicitly asked for a workspace and got
    it wrong should see an error, not be silently redirected somewhere they didn't ask to go.

    Does NOT check whether `user` is actually a member of the resolved shared workspace -- membership/role
    authorization is P3.2.2's job, deliberately not built here. Resolving an identity and authorizing an
    action against it are two different questions; conflating them here would make P3.2.2 harder to build
    correctly later, not easier. Knowing a workspace id and having it resolve successfully is not the same
    as being granted anything.
    """
    uid = str(user["_id"])
    if not requested_workspace_id:
        return WorkspaceIdentity(kind="personal", user_id=uid, workspace_doc_id=None,
                                  canonical=_canonical_personal(uid))
    try:
        oid = ObjectId(requested_workspace_id)
    except (InvalidId, TypeError):
        raise WorkspaceNotFound(requested_workspace_id)
    doc = db.workspaces.find_one({"_id": oid})
    if doc is None:
        raise WorkspaceNotFound(requested_workspace_id)
    return WorkspaceIdentity(kind="shared", user_id=uid, workspace_doc_id=oid,
                              canonical=_canonical_shared(str(oid)))


def _ensure_owner_membership(db, workspace_id: ObjectId, user_id: str) -> None:
    """Idempotent: creating the same (workspace_id, user_id) owner membership twice is a no-op, not an
    error. Insert first; only consult persisted state if the insert itself raises -- never on the plain
    success path.

    Why ANY exception from the insert triggers a read-back, not just DuplicateKeyError specifically: a
    DuplicateKeyError is an unambiguous, server-confirmed "this key already exists" signal, but a network
    error or timeout is genuinely ambiguous -- the write may have landed on the server even though this
    process never saw the acknowledgement. Both cases need the same answer to the same question: what is
    actually persisted right now? So both are handled by the one read-back below, not two different paths.

    After a read-back, exactly one of three things is true, and each gets its own, never-conflated,
    outcome:
      - A membership exists with role "owner": whatever the insert's own exception meant, the end state is
        exactly what was wanted. Treated as success (returns normally).
      - A membership exists with any OTHER role: a real invariant violation. Raises
        WorkspaceOwnerInvariantViolated -- never silently accepted, never silently corrected (this helper
        does not manage roles; see P3.2.2 for that).
      - No membership exists at all: the insert's failure was real, not ambiguous. The ORIGINAL exception
        is re-raised as-is (same type, same message, same traceback) -- never swallowed, never replaced
        with a generic one.

    If the read-back itself raises (e.g. the database is unavailable), raises WorkspaceStateUnverifiable,
    chaining the read failure -- this function never reports success when the true state is unknown.
    """
    try:
        db.workspace_memberships.insert_one(
            {"workspace_id": workspace_id, "user_id": user_id, "role": "owner", "joined_at": time.time()})
        return
    except Exception as insert_err:
        try:
            existing = db.workspace_memberships.find_one({"workspace_id": workspace_id, "user_id": user_id})
        except Exception as read_err:
            raise WorkspaceStateUnverifiable(
                f"workspace_id={workspace_id} user_id={user_id}: insert raised "
                f"{type(insert_err).__name__} and the follow-up read to check the real state also failed"
            ) from read_err
        if existing is None:
            raise insert_err  # confirmed absent: the original failure was real, not ambiguous
        if existing.get("role") != "owner":
            raise WorkspaceOwnerInvariantViolated(
                f"workspace_id={workspace_id} user_id={user_id} has role {existing.get('role')!r}, "
                f"not 'owner'"
            ) from insert_err
        # existing role IS "owner" -- success, nothing further to do.


def create_shared_workspace(db, owner_user: dict, name: str) -> dict:
    """Create a new shared workspace with `owner_user` as its sole Owner. The creator identity comes only
    from the already-authenticated `owner_user` document -- never a client-supplied id.

    Partial-failure safety, no transaction (this codebase's own established convention -- see
    account_deletion.py's docstring on tombstone-first idempotent staging -- is compensating operations
    instead of a multi-document transaction; followed here, not reinvented, and not assumed available
    without checking: no code anywhere in this repository uses `start_session`/`with_transaction`). The
    `workspaces` document itself always carries `owner_user_id`, so it is never truly "ownerless" even for
    the instant between the two inserts below.

    Compensation is deliberately NOT automatic for every failure -- only for a CONFIRMED-absent membership
    (`_ensure_owner_membership` already did the work of telling the difference):
      - `WorkspaceOwnerInvariantViolated`: the membership exists but with the wrong role. Compensating by
        deleting the workspace would not fix that, and this function has no business silently rewriting
        someone's role either -- the error propagates untouched, the workspace is left exactly as it is for
        a human/operator to resolve.
      - `WorkspaceStateUnverifiable`: the true state is genuinely unknown. Deleting the workspace here could
        orphan an owner-membership that actually did get written -- the error propagates, nothing is
        deleted, by design (per the same reasoning the helper itself documents).
      - Any other exception: `_ensure_owner_membership` has already confirmed the membership never landed.
        Only here is it safe to delete the just-created workspace before re-raising, so no half-created,
        genuinely-ownerless workspace is ever left behind by THIS call's own confirmed failure.
    """
    workspace = {"name": name, "owner_user_id": str(owner_user["_id"]), "created_at": time.time()}
    workspace_id = db.workspaces.insert_one(workspace).inserted_id
    try:
        _ensure_owner_membership(db, workspace_id, str(owner_user["_id"]))
    except (WorkspaceOwnerInvariantViolated, WorkspaceStateUnverifiable):
        raise  # state is confirmed-inconsistent or genuinely unknown -- never compensate in either case
    except Exception:
        db.workspaces.delete_one({"_id": workspace_id})  # confirmed-absent membership -- safe to compensate
        raise
    workspace["_id"] = workspace_id
    return workspace


# --- Phase 3.2.2: role authorization and member management ---------------------------------------------

_ROLE_RANK = {"viewer": 0, "member": 1, "admin": 2, "owner": 3}
_GRANTABLE_ROLES = {"admin", "member", "viewer"}  # "owner" is never granted here -- see create_shared_workspace


def require_role(db, identity: WorkspaceIdentity, min_role: str) -> dict:
    """Returns the effective membership for `identity` if it satisfies `min_role`
    ("viewer"/"member"/"admin"/"owner"); raises WorkspaceAccessDenied otherwise.

    A PERSONAL identity always satisfies any check -- a personal workspace has exactly one person in it,
    by definition, with full control over it. No `workspace_memberships` document is read (consistent with
    resolve_workspace_identity's own "no DB read for personal" design); returns a synthetic
    {"role": "owner", ...} shape so callers never need an `if identity.is_personal` branch of their own.

    A SHARED identity is checked against the real membership document for
    (identity.workspace_doc_id, identity.user_id). A missing membership and an insufficient role both raise
    the SAME exception -- see WorkspaceAccessDenied's own docstring for why that's deliberate, not an
    oversight.
    """
    if identity.is_personal:
        return {"workspace_id": None, "user_id": identity.user_id, "role": "owner"}
    membership = db.workspace_memberships.find_one(
        {"workspace_id": identity.workspace_doc_id, "user_id": identity.user_id})
    if membership is None:
        raise WorkspaceAccessDenied(
            f"user_id={identity.user_id} is not a member of workspace_id={identity.workspace_doc_id}")
    if _ROLE_RANK.get(membership["role"], -1) < _ROLE_RANK[min_role]:
        raise WorkspaceAccessDenied(
            f"user_id={identity.user_id} has role {membership['role']!r}, which does not satisfy "
            f"minimum {min_role!r}")
    return membership


def add_member(db, workspace_id: ObjectId, user_id: str, role: str, granter_role: str) -> dict:
    """Add `user_id` to `workspace_id` with `role`. `role` must be one of _GRANTABLE_ROLES -- "owner" is
    never assigned here; a workspace gets its Owner exclusively through create_shared_workspace, and there
    is deliberately no path here to grant a second Owner.

    `granter_role` is the authenticated caller's own effective role in this workspace (as returned by
    require_role) -- enforced HERE, in the data layer, not only by the router's own min-role gate, so the
    rule holds even if this function is ever called directly: only the Owner may grant the Admin role; an
    Admin may grant Member or Viewer but not Admin (owner-approved policy, P3.2.2 remediation). Raises
    WorkspaceGrantNotAllowed if `granter_role` lacks the authority for the requested `role`.

    Raises ValueError for an ungrantable role (a caller/validation error, not a data-consistency concern --
    distinct from every exception above, which are all about state, not input shape).

    Raises DuplicateKeyError, UNCAUGHT, if the user is already a member. This is intentionally different
    from _ensure_owner_membership's own retry-tolerant handling: that function exists because workspace
    CREATION's network ambiguity is a real, expected scenario worth absorbing; adding an already-present
    member here is an ordinary caller mistake (or a genuine double-submit) that should surface immediately
    and plainly, not be silently treated as success.
    """
    if role not in _GRANTABLE_ROLES:
        raise ValueError(f"role must be one of {sorted(_GRANTABLE_ROLES)}, got {role!r}")
    if role == "admin" and granter_role != "owner":
        raise WorkspaceGrantNotAllowed(
            f"granter_role={granter_role!r} cannot grant the Admin role; only the Owner can")
    doc = {"workspace_id": workspace_id, "user_id": user_id, "role": role, "joined_at": time.time()}
    db.workspace_memberships.insert_one(doc)
    return doc


def remove_member(db, workspace_id: ObjectId, user_id: str, remover_role: str) -> bool:
    """Remove `user_id`'s membership in `workspace_id`. Returns True if a membership was actually removed,
    False if none existed for that pair (an idempotent no-op, matching ordinary DELETE semantics).

    Refuses outright (WorkspaceOwnerRemovalRefused) if `user_id` is the workspace's Owner -- checked
    against the `workspaces` document's own `owner_user_id` field directly, not just the membership's role,
    so this holds even if a membership document were ever missing or inconsistent. See
    WorkspaceOwnerRemovalRefused's own docstring: this applies to anyone attempting the removal, not only
    to the Owner removing themself.

    `remover_role` is the authenticated caller's own effective role in this workspace -- enforced HERE, not
    only by the router's min-role gate: only the Owner may remove a target whose current role is Admin; an
    Admin may remove a Member or Viewer (owner-approved policy, P3.2.2 remediation). Checked against the
    target's real, persisted membership role, not the caller's intent, so a stale/incorrect `role` argument
    elsewhere can never be used to bypass this. Raises WorkspaceRemovalNotAllowed if `remover_role` lacks
    the authority to remove the target's current role. A side effect, same as before: an Admin removing an
    Admin is refused even when that Admin is removing themself -- this module still does not implement a
    distinct voluntary self-removal path (see this module's own top docstring).
    """
    workspace = db.workspaces.find_one({"_id": workspace_id})
    if workspace is not None and workspace.get("owner_user_id") == user_id:
        raise WorkspaceOwnerRemovalRefused(f"workspace_id={workspace_id}: cannot remove the Owner")
    target = db.workspace_memberships.find_one({"workspace_id": workspace_id, "user_id": user_id})
    if target is not None and target.get("role") == "admin" and remover_role != "owner":
        raise WorkspaceRemovalNotAllowed(
            f"remover_role={remover_role!r} cannot remove an Admin; only the Owner can")
    result = db.workspace_memberships.delete_one({"workspace_id": workspace_id, "user_id": user_id})
    return result.deleted_count > 0


def list_memberships_for_user(db, user_id: str) -> list[dict]:
    """Every SHARED workspace `user_id` is a member of, joined with that workspace's own name and the
    caller's role in it. The personal workspace is deliberately never included -- it is not a stored
    resource to list (see this module's own top docstring); a caller enumerating "my workspaces" in a UI
    sense gets back only the real, persisted ones.
    """
    memberships = list(db.workspace_memberships.find({"user_id": user_id}))
    if not memberships:
        return []
    workspaces_by_id = {w["_id"]: w for w in db.workspaces.find({"_id": {"$in": [m["workspace_id"] for m in memberships]}})}
    out = []
    for m in memberships:
        w = workspaces_by_id.get(m["workspace_id"])
        if w is None:
            continue  # an orphaned membership (should not happen in normal operation) -- skip, never crash
        out.append({"workspace_id": str(w["_id"]), "name": w["name"], "role": m["role"]})
    return out
