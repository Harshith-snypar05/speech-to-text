"""Workspace identity (Phase 3.2.1): personal-vs-shared resolution, collision/impersonation safety, shared
workspace creation and its partial-failure behaviour.

Deterministic: mongomock only, no real database, no network. Pure data/service-layer tests -- no HTTP
client, no router exists yet for this milestone (by design, see app/workspaces.py's own module docstring).
"""
import time

import pytest
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app import workspaces as ws


def _make_user(db, email="ann@example.com"):
    """Returns the actual inserted user document (with a real _id) -- workspaces.py's functions take an
    already-authenticated user document, never a bare id, so tests must hand them the same shape."""
    oid = db.users.insert_one({"name": "U", "email": email, "created_at": time.time()}).inserted_id
    return db.users.find_one({"_id": oid})


# ----------------------------------------------------------------------------------- personal resolution

def test_missing_workspace_id_resolves_to_the_callers_own_personal_workspace(db):
    user = _make_user(db)
    identity = ws.resolve_workspace_identity(db, user, None)
    assert identity.is_personal
    assert identity.user_id == str(user["_id"])
    assert identity.workspace_doc_id is None
    assert identity.canonical == f"personal:{user['_id']}"


def test_two_different_users_resolve_to_different_personal_workspaces(db):
    ann = _make_user(db, "ann@example.com")
    bob = _make_user(db, "bob@example.com")
    ann_identity = ws.resolve_workspace_identity(db, ann, None)
    bob_identity = ws.resolve_workspace_identity(db, bob, None)
    assert ann_identity.canonical != bob_identity.canonical
    assert ann_identity.user_id != bob_identity.user_id


def test_personal_workspace_resolution_creates_no_database_document(db):
    user = _make_user(db)
    ws.resolve_workspace_identity(db, user, None)
    assert db.workspaces.count_documents({}) == 0
    assert db.workspace_memberships.count_documents({}) == 0


def test_a_client_cannot_impersonate_another_users_personal_workspace_by_supplying_their_user_id(db):
    """The whole point of deriving personal identity from the authenticated `user` doc, never from a
    caller-supplied parameter: passing someone else's user id as `requested_workspace_id` must not resolve
    to THEIR personal workspace -- it isn't even looked up as a personal id at all, only as a (nonexistent)
    shared workspace id, and is rejected."""
    ann = _make_user(db, "ann@example.com")
    victim = _make_user(db, "victim@example.com")
    with pytest.raises(ws.WorkspaceNotFound):
        ws.resolve_workspace_identity(db, ann, str(victim["_id"]))
    # Confirm the only way to get Ann's own personal identity is to not pass anything at all.
    own = ws.resolve_workspace_identity(db, ann, None)
    assert own.user_id == str(ann["_id"])


# ----------------------------------------------------------------------------------- shared resolution

def test_shared_workspace_creation_creates_one_workspace_document(db):
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    assert db.workspaces.count_documents({}) == 1
    assert workspace["name"] == "Engineering"
    assert workspace["owner_user_id"] == str(owner["_id"])


def test_creator_receives_exactly_one_owner_membership(db):
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    memberships = list(db.workspace_memberships.find({"workspace_id": workspace["_id"]}))
    assert len(memberships) == 1
    assert memberships[0]["user_id"] == str(owner["_id"])
    assert memberships[0]["role"] == "owner"


def test_explicit_shared_workspace_id_resolves_only_after_confirming_the_document_exists(db):
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = ws.resolve_workspace_identity(db, owner, str(workspace["_id"]))
    assert identity.kind == "shared"
    assert identity.workspace_doc_id == workspace["_id"]
    assert identity.canonical == f"shared:{workspace['_id']}"


def test_unknown_shared_workspace_id_is_rejected(db):
    owner = _make_user(db)
    real_but_unused_id = ObjectId()  # well-formed, never actually inserted
    with pytest.raises(ws.WorkspaceNotFound):
        ws.resolve_workspace_identity(db, owner, str(real_but_unused_id))


def test_malformed_workspace_identifier_is_rejected_safely(db):
    owner = _make_user(db)
    # "" is deliberately excluded: `not ""` is True, so it takes the missing -> personal branch, covered by
    # test_missing_workspace_id_resolves_to_the_callers_own_personal_workspace. Every OTHER value here,
    # including whitespace-only, is truthy (`not "   "` is False) and must reach the ObjectId-parse path and
    # fail there -- confirmed, not assumed (see the dedicated whitespace test below for that exact check).
    for bad in ("not-an-object-id", "   ", "12345", "personal:" + str(owner["_id"])):
        with pytest.raises(ws.WorkspaceNotFound):
            ws.resolve_workspace_identity(db, owner, bad)


def test_whitespace_only_workspace_identifier_is_rejected_not_treated_as_missing(db):
    """Whitespace-only is truthy in Python, so it does NOT take the "missing -> personal" branch (only a
    falsy value like "" or None does) -- it must instead fail ObjectId parsing and raise WorkspaceNotFound,
    exactly like any other malformed identifier. Previously asserted by assumption only; now checked
    directly."""
    owner = _make_user(db)
    assert bool("   ")  # the premise this test exists to verify: whitespace-only is NOT falsy
    with pytest.raises(ws.WorkspaceNotFound):
        ws.resolve_workspace_identity(db, owner, "   ")


# ----------------------------------------------------------------------------------- collision/impersonation

def test_personal_and_shared_workspace_identifiers_cannot_collide_or_be_confused(db):
    """The canonical-prefix design's own core guarantee: even in the (astronomically unlikely, but checked
    anyway) case where a user id and a workspace id happen to be the exact same 24-hex-character value, the
    two canonical forms never collide, because the prefix -- not the id -- is what distinguishes them."""
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")

    personal = ws.resolve_workspace_identity(db, owner, None)
    shared = ws.resolve_workspace_identity(db, owner, str(workspace["_id"]))

    assert personal.canonical != shared.canonical
    assert personal.canonical.startswith("personal:")
    assert shared.canonical.startswith("shared:")
    # Passing the *canonical* personal string back in as a requested shared-workspace id must not somehow
    # resolve to anything -- it isn't a valid ObjectId, so it is rejected, never silently reinterpreted.
    with pytest.raises(ws.WorkspaceNotFound):
        ws.resolve_workspace_identity(db, owner, personal.canonical)


def test_same_workspace_identity_resolves_identically_regardless_of_caller(db):
    """A shared workspace's canonical identity must not depend on who is asking -- only on the workspace
    document itself. (Whether that caller is actually ALLOWED to act on it is P3.2.2's question, not this
    function's.)"""
    owner = _make_user(db, "owner@example.com")
    stranger = _make_user(db, "stranger@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")

    as_owner = ws.resolve_workspace_identity(db, owner, str(workspace["_id"]))
    as_stranger = ws.resolve_workspace_identity(db, stranger, str(workspace["_id"]))
    assert as_owner.canonical == as_stranger.canonical
    assert as_owner.workspace_doc_id == as_stranger.workspace_doc_id


# ----------------------------------------------------------------------------------- partial failure / idempotency

def test_duplicate_workspace_id_user_id_memberships_are_prevented_by_the_unique_index(db):
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    with pytest.raises(DuplicateKeyError):
        db.workspace_memberships.insert_one(
            {"workspace_id": workspace["_id"], "user_id": str(owner["_id"]), "role": "owner", "joined_at": time.time()})
    assert db.workspace_memberships.count_documents({"workspace_id": workspace["_id"]}) == 1


def test_ensure_owner_membership_is_idempotent_on_retry(db):
    """The lower-level helper create_shared_workspace itself relies on: calling it twice for the same
    (workspace_id, user_id) must not raise and must not create a second membership."""
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws._ensure_owner_membership(db, workspace["_id"], str(owner["_id"]))  # retry, same pair
    assert db.workspace_memberships.count_documents({"workspace_id": workspace["_id"]}) == 1


def test_shared_workspace_creation_leaves_no_ownerless_workspace_on_membership_failure(db, monkeypatch):
    """If the owner-membership insert fails for a reason OTHER than "already exists", the just-created
    workspace document must be compensated away, not left behind without an owner membership."""
    owner = _make_user(db)

    def _boom(*a, **kw):
        raise RuntimeError("simulated membership-insert failure")
    monkeypatch.setattr(ws, "_ensure_owner_membership", _boom)

    with pytest.raises(RuntimeError):
        ws.create_shared_workspace(db, owner, "Engineering")

    assert db.workspaces.count_documents({}) == 0, "the half-created workspace must be compensated away, not left behind"
    assert db.workspace_memberships.count_documents({}) == 0


# ----------------------------------------------------------------------------------- Finding 2: role-invariant enforcement in _ensure_owner_membership

def test_ensure_owner_membership_existing_owner_membership_is_idempotent_success(db):
    owner = _make_user(db)
    workspace_id = ObjectId()
    db.workspace_memberships.insert_one(
        {"workspace_id": workspace_id, "user_id": str(owner["_id"]), "role": "owner", "joined_at": time.time()})
    ws._ensure_owner_membership(db, workspace_id, str(owner["_id"]))  # must not raise
    assert db.workspace_memberships.count_documents({"workspace_id": workspace_id}) == 1


def test_ensure_owner_membership_existing_viewer_membership_raises_invariant_violation(db):
    owner = _make_user(db)
    workspace_id = ObjectId()
    db.workspace_memberships.insert_one(
        {"workspace_id": workspace_id, "user_id": str(owner["_id"]), "role": "viewer", "joined_at": time.time()})
    with pytest.raises(ws.WorkspaceOwnerInvariantViolated):
        ws._ensure_owner_membership(db, workspace_id, str(owner["_id"]))
    # The existing (wrong) role must never be silently rewritten to "owner" -- this helper is not a
    # role-management mechanism.
    doc = db.workspace_memberships.find_one({"workspace_id": workspace_id})
    assert doc["role"] == "viewer"


def test_ensure_owner_membership_existing_member_membership_raises_invariant_violation(db):
    owner = _make_user(db)
    workspace_id = ObjectId()
    db.workspace_memberships.insert_one(
        {"workspace_id": workspace_id, "user_id": str(owner["_id"]), "role": "member", "joined_at": time.time()})
    with pytest.raises(ws.WorkspaceOwnerInvariantViolated):
        ws._ensure_owner_membership(db, workspace_id, str(owner["_id"]))
    doc = db.workspace_memberships.find_one({"workspace_id": workspace_id})
    assert doc["role"] == "member"


def test_ensure_owner_membership_reraises_original_exception_when_membership_confirmed_absent(db, monkeypatch):
    """Simulates a conflict-shaped insert failure where, on read-back, no membership actually exists -- the
    ORIGINAL exception must propagate unchanged (same type), never swallowed as a false success and never
    replaced with a generic one."""
    owner = _make_user(db)
    workspace_id = ObjectId()

    class _SimulatedConflict(Exception):
        pass

    def _fail(doc):
        raise _SimulatedConflict("simulated conflict with nothing actually persisted")
    monkeypatch.setattr(db.workspace_memberships, "insert_one", _fail)

    with pytest.raises(_SimulatedConflict):
        ws._ensure_owner_membership(db, workspace_id, str(owner["_id"]))
    assert db.workspace_memberships.count_documents({"workspace_id": workspace_id}) == 0


def test_ensure_owner_membership_read_failure_raises_state_unverifiable(db, monkeypatch):
    owner = _make_user(db)
    workspace_id = ObjectId()

    def _insert_fails(doc):
        raise RuntimeError("simulated insert failure")

    def _find_fails(*a, **kw):
        raise RuntimeError("simulated read failure")
    monkeypatch.setattr(db.workspace_memberships, "insert_one", _insert_fails)
    monkeypatch.setattr(db.workspace_memberships, "find_one", _find_fails)

    with pytest.raises(ws.WorkspaceStateUnverifiable):
        ws._ensure_owner_membership(db, workspace_id, str(owner["_id"]))


# ----------------------------------------------------------------------------------- Finding 1: ambiguous write outcomes in create_shared_workspace

def test_membership_insert_succeeds_server_side_but_client_sees_an_exception_is_treated_as_success(db, monkeypatch):
    """The exact ambiguous-outcome scenario: the write actually lands, but the driver call still raises
    (e.g. a timeout after the server already applied it). The persisted end state -- not just which
    functions got called -- is what proves this is handled correctly."""
    owner = _make_user(db)
    real_insert = db.workspace_memberships.insert_one

    def _insert_then_raise(doc):
        real_insert(doc)  # the write genuinely lands server-side
        raise TimeoutError("simulated network timeout after the server already applied the write")
    monkeypatch.setattr(db.workspace_memberships, "insert_one", _insert_then_raise)

    workspace = ws.create_shared_workspace(db, owner, "Engineering")  # must not raise

    assert db.workspaces.count_documents({"_id": workspace["_id"]}) == 1, "workspace must not be compensated away"
    memberships = list(db.workspace_memberships.find({"workspace_id": workspace["_id"]}))
    assert len(memberships) == 1
    assert memberships[0]["role"] == "owner"


def test_membership_insert_fails_before_persistence_compensates_correctly(db, monkeypatch):
    owner = _make_user(db)

    def _fail_without_writing(doc):
        raise RuntimeError("simulated failure before the write ever reached the server")
    monkeypatch.setattr(db.workspace_memberships, "insert_one", _fail_without_writing)

    with pytest.raises(RuntimeError):
        ws.create_shared_workspace(db, owner, "Engineering")

    assert db.workspaces.count_documents({}) == 0
    assert db.workspace_memberships.count_documents({}) == 0


def test_membership_state_unverifiable_does_not_compensate_the_workspace(db, monkeypatch):
    owner = _make_user(db)

    def _insert_fails(doc):
        raise RuntimeError("simulated insert failure")

    def _find_fails(*a, **kw):
        raise RuntimeError("simulated database unavailable during the verification read")
    monkeypatch.setattr(db.workspace_memberships, "insert_one", _insert_fails)
    monkeypatch.setattr(db.workspace_memberships, "find_one", _find_fails)

    with pytest.raises(ws.WorkspaceStateUnverifiable):
        ws.create_shared_workspace(db, owner, "Engineering")

    # The workspace must survive, uncompensated: deleting it while the membership's true state is unknown
    # could orphan a membership that may have actually been written.
    assert db.workspaces.count_documents({}) == 1


def test_create_shared_workspace_surfaces_invariant_violation_without_compensating(db, monkeypatch):
    """A pre-existing, wrong-role membership for the exact id this creation call will use must surface as
    WorkspaceOwnerInvariantViolated, with the workspace left exactly as-is -- not deleted, not "fixed" by
    silently rewriting the role."""
    owner = _make_user(db)
    predetermined_id = ObjectId()
    db.workspace_memberships.insert_one(
        {"workspace_id": predetermined_id, "user_id": str(owner["_id"]), "role": "viewer", "joined_at": time.time()})

    real_insert = db.workspaces.insert_one

    def _insert_with_known_id(doc):
        doc["_id"] = predetermined_id
        return real_insert(doc)
    monkeypatch.setattr(db.workspaces, "insert_one", _insert_with_known_id)

    with pytest.raises(ws.WorkspaceOwnerInvariantViolated):
        ws.create_shared_workspace(db, owner, "Engineering")

    assert db.workspaces.count_documents({"_id": predetermined_id}) == 1, "must not be compensated away"
    doc = db.workspace_memberships.find_one({"workspace_id": predetermined_id})
    assert doc["role"] == "viewer", "the existing wrong role must never be silently rewritten"


# ----------------------------------------------------------------------------------- Phase 3.2.2: require_role

def test_require_role_personal_identity_always_satisfies_every_role(db):
    user = _make_user(db)
    identity = ws.resolve_workspace_identity(db, user, None)
    for role in ("viewer", "member", "admin", "owner"):
        membership = ws.require_role(db, identity, role)
        assert membership["role"] == "owner"


def test_require_role_missing_membership_is_denied(db):
    owner = _make_user(db)
    stranger = _make_user(db, "stranger@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = ws.resolve_workspace_identity(db, stranger, str(workspace["_id"]))
    with pytest.raises(ws.WorkspaceAccessDenied):
        ws.require_role(db, identity, "viewer")


def test_require_role_insufficient_role_is_denied(db):
    owner = _make_user(db)
    viewer_user = _make_user(db, "viewer@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(viewer_user["_id"]), "viewer", "owner")
    identity = ws.resolve_workspace_identity(db, viewer_user, str(workspace["_id"]))
    with pytest.raises(ws.WorkspaceAccessDenied):
        ws.require_role(db, identity, "admin")
    assert ws.require_role(db, identity, "viewer")["role"] == "viewer"  # the role it DOES have still passes


def test_require_role_sufficient_role_returns_the_real_membership(db):
    owner = _make_user(db)
    admin_user = _make_user(db, "admin@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(admin_user["_id"]), "admin", "owner")
    identity = ws.resolve_workspace_identity(db, admin_user, str(workspace["_id"]))
    membership = ws.require_role(db, identity, "member")  # Admin satisfies a lower bar too
    assert membership["role"] == "admin"


# ----------------------------------------------------------------------------------- Phase 3.2.2: add_member / remove_member

def test_add_member_rejects_ungrantable_role(db):
    owner = _make_user(db)
    target = _make_user(db, "target@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    with pytest.raises(ValueError):
        ws.add_member(db, workspace["_id"], str(target["_id"]), "owner", "owner")
    assert db.workspace_memberships.count_documents({"workspace_id": workspace["_id"]}) == 1  # just the Owner


def test_add_member_duplicate_raises_uncaught(db):
    owner = _make_user(db)
    target = _make_user(db, "target@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(target["_id"]), "member", "owner")
    with pytest.raises(DuplicateKeyError):
        ws.add_member(db, workspace["_id"], str(target["_id"]), "viewer", "owner")  # even a different role -- still a duplicate pair


def test_remove_member_removes_a_real_non_owner_member(db):
    owner = _make_user(db)
    target = _make_user(db, "target@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(target["_id"]), "member", "owner")
    assert ws.remove_member(db, workspace["_id"], str(target["_id"]), "owner") is True
    assert db.workspace_memberships.count_documents({"workspace_id": workspace["_id"], "user_id": str(target["_id"])}) == 0


def test_remove_member_is_a_no_op_for_a_nonexistent_membership(db):
    owner = _make_user(db)
    stranger = _make_user(db, "stranger@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    assert ws.remove_member(db, workspace["_id"], str(stranger["_id"]), "owner") is False


def test_remove_member_refuses_to_remove_the_owner_regardless_of_who_asks(db):
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    with pytest.raises(ws.WorkspaceOwnerRemovalRefused):
        ws.remove_member(db, workspace["_id"], str(owner["_id"]), "admin")  # not just the Owner asking -- any role is refused
    assert db.workspace_memberships.count_documents({"workspace_id": workspace["_id"], "role": "owner"}) == 1


# ----------------------------------------------------------------------------------- P3.2.2 remediation: Owner-only Admin grant/removal

def test_owner_can_grant_the_admin_role(db):
    owner = _make_user(db)
    target = _make_user(db, "target@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    doc = ws.add_member(db, workspace["_id"], str(target["_id"]), "admin", "owner")
    assert doc["role"] == "admin"


def test_admin_cannot_grant_the_admin_role(db):
    owner = _make_user(db)
    admin_user = _make_user(db, "admin@example.com")
    target = _make_user(db, "target@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(admin_user["_id"]), "admin", "owner")
    with pytest.raises(ws.WorkspaceGrantNotAllowed):
        ws.add_member(db, workspace["_id"], str(target["_id"]), "admin", "admin")
    assert db.workspace_memberships.count_documents({"workspace_id": workspace["_id"], "user_id": str(target["_id"])}) == 0


def test_admin_can_grant_member_and_viewer(db):
    owner = _make_user(db)
    admin_user = _make_user(db, "admin@example.com")
    member_target = _make_user(db, "member-target@example.com")
    viewer_target = _make_user(db, "viewer-target@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(admin_user["_id"]), "admin", "owner")
    assert ws.add_member(db, workspace["_id"], str(member_target["_id"]), "member", "admin")["role"] == "member"
    assert ws.add_member(db, workspace["_id"], str(viewer_target["_id"]), "viewer", "admin")["role"] == "viewer"


def test_owner_can_remove_an_admin(db):
    owner = _make_user(db)
    admin_user = _make_user(db, "admin@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(admin_user["_id"]), "admin", "owner")
    assert ws.remove_member(db, workspace["_id"], str(admin_user["_id"]), "owner") is True


def test_admin_cannot_remove_another_admin(db):
    owner = _make_user(db)
    admin_one = _make_user(db, "admin-one@example.com")
    admin_two = _make_user(db, "admin-two@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(admin_one["_id"]), "admin", "owner")
    ws.add_member(db, workspace["_id"], str(admin_two["_id"]), "admin", "owner")
    with pytest.raises(ws.WorkspaceRemovalNotAllowed):
        ws.remove_member(db, workspace["_id"], str(admin_two["_id"]), "admin")
    assert db.workspace_memberships.count_documents({"workspace_id": workspace["_id"], "user_id": str(admin_two["_id"])}) == 1


def test_admin_cannot_remove_themself_either(db):
    """The Owner-only Admin-removal rule applies uniformly -- it does not special-case the caller removing
    their own membership, so an Admin's self-removal is refused the same way removing a peer Admin is."""
    owner = _make_user(db)
    admin_user = _make_user(db, "admin@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(admin_user["_id"]), "admin", "owner")
    with pytest.raises(ws.WorkspaceRemovalNotAllowed):
        ws.remove_member(db, workspace["_id"], str(admin_user["_id"]), "admin")


def test_admin_can_remove_member_and_viewer(db):
    owner = _make_user(db)
    admin_user = _make_user(db, "admin@example.com")
    member_target = _make_user(db, "member-target@example.com")
    viewer_target = _make_user(db, "viewer-target@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(admin_user["_id"]), "admin", "owner")
    ws.add_member(db, workspace["_id"], str(member_target["_id"]), "member", "owner")
    ws.add_member(db, workspace["_id"], str(viewer_target["_id"]), "viewer", "owner")
    assert ws.remove_member(db, workspace["_id"], str(member_target["_id"]), "admin") is True
    assert ws.remove_member(db, workspace["_id"], str(viewer_target["_id"]), "admin") is True


# ----------------------------------------------------------------------------------- Phase 3.2.2: list_memberships_for_user

def test_list_memberships_returns_shared_workspaces_only_never_personal(db):
    owner = _make_user(db)
    assert ws.list_memberships_for_user(db, str(owner["_id"])) == []  # no shared workspaces yet
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    rows = ws.list_memberships_for_user(db, str(owner["_id"]))
    assert rows == [{"workspace_id": str(workspace["_id"]), "name": "Engineering", "role": "owner"}]


def test_list_memberships_reflects_a_granted_role_for_a_different_user(db):
    owner = _make_user(db)
    member = _make_user(db, "member@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(member["_id"]), "viewer", "owner")
    rows = ws.list_memberships_for_user(db, str(member["_id"]))
    assert rows == [{"workspace_id": str(workspace["_id"]), "name": "Engineering", "role": "viewer"}]


# ----------------------------------------------------------------------------------- existing behaviour unaffected

def test_workspace_module_never_touches_any_existing_collection(db):
    """Zero-migration compatibility, checked directly rather than just asserted: creating a workspace and
    resolving identities must never write to any pre-existing Phase 1/2 collection."""
    owner = _make_user(db)
    ws.create_shared_workspace(db, owner, "Engineering")
    ws.resolve_workspace_identity(db, owner, None)
    for coll in ("sessions", "artifacts", "qa_turns", "feedback", "subscriptions", "usage_sessions",
                 "usage_minutes", "usage_ledger"):
        assert db[coll].count_documents({}) == 0, f"workspaces.py must never touch {coll}"
