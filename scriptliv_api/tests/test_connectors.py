"""Connector ownership and permission model (Phase 3.2.3): data/service-layer tests for connector
ownership, the permission matrix, the action taxonomy (D5), and the D2 membership-removal grant cleanup.

Deterministic: mongomock only, no real database, no network. Pure data/service-layer tests -- no HTTP
client (see test_connectors_api.py for the router-level tests).
"""
import time

import pytest
from pymongo.errors import DuplicateKeyError

from app import connectors as conn
from app import workspaces as ws


def _make_user(db, email="ann@example.com"):
    oid = db.users.insert_one({"name": "U", "email": email, "created_at": time.time()}).inserted_id
    return db.users.find_one({"_id": oid})


def _personal_identity(db, user):
    return ws.resolve_workspace_identity(db, user, None)


def _shared_identity(db, user, workspace):
    return ws.resolve_workspace_identity(db, user, str(workspace["_id"]))


# ----------------------------------------------------------------------------------- D1: ownership, multiple connectors

def test_personal_connector_is_owned_by_the_resolving_user(db):
    user = _make_user(db)
    identity = _personal_identity(db, user)
    c = conn.create_connector(db, identity, "jira", str(user["_id"]))
    assert c["owner_kind"] == "personal"
    assert c["owner_canonical"] == f"personal:{user['_id']}"
    assert c["owner_workspace_id"] is None
    assert c["owner_user_id"] == str(user["_id"])
    assert c["status"] == "needs_reauth"


def test_shared_connector_is_owned_by_the_workspace_not_a_person(db):
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    assert c["owner_kind"] == "shared"
    assert c["owner_canonical"] == f"shared:{workspace['_id']}"
    assert c["owner_workspace_id"] == workspace["_id"]
    assert c["owner_user_id"] is None


def test_multiple_connectors_for_the_same_provider_are_allowed(db):
    """D1 (OWNER APPROVED 2026-12-12): no uniqueness constraint on (owner_canonical, provider)."""
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = _shared_identity(db, owner, workspace)
    first = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    second = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    assert first["_id"] != second["_id"]
    assert len(conn.list_connectors_for_identity(db, identity)) == 2


def test_connector_identity_is_independent_of_provider_type(db):
    """A connector's own _id, not its provider string, is what every lookup/authorization check keys on."""
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = _shared_identity(db, owner, workspace)
    jira = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    calendar = conn.create_connector(db, identity, "google_calendar", str(owner["_id"]))
    assert jira["_id"] != calendar["_id"]
    fetched = conn.get_connector_for_caller(db, str(owner["_id"]), str(jira["_id"]), "viewer")
    assert fetched["provider"] == "jira"


def test_display_name_is_not_a_uniqueness_key(db):
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = _shared_identity(db, owner, workspace)
    a = conn.create_connector(db, identity, "jira", str(owner["_id"]), display_name="Team Jira")
    b = conn.create_connector(db, identity, "jira", str(owner["_id"]), display_name="Team Jira")
    assert a["_id"] != b["_id"]  # same provider AND same display_name -- still two distinct connectors


# ----------------------------------------------------------------------------------- ownership immutability / provenance

def test_connector_ownership_never_changes_across_other_operations(db):
    owner = _make_user(db)
    admin_user = _make_user(db, "admin@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(admin_user["_id"]), "admin", "owner")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))

    conn.update_display_name(db, c, "Renamed")
    conn.grant_permission(db, c["_id"], "role", "member", None, ["read"], str(owner["_id"]))
    conn.revoke_connector(db, c)

    final = db.connectors.find_one({"_id": c["_id"]})
    assert final["owner_canonical"] == c["owner_canonical"]
    assert final["owner_kind"] == c["owner_kind"]
    assert final["owner_workspace_id"] == c["owner_workspace_id"]
    assert final["owner_user_id"] == c["owner_user_id"]


def test_connected_by_user_id_is_distinct_from_owner_and_grants_no_standing(db):
    owner = _make_user(db)
    admin_user = _make_user(db, "admin@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(admin_user["_id"]), "admin", "owner")
    identity = _shared_identity(db, admin_user, workspace)
    # the ADMIN connects it -- connected_by_user_id records them, but ownership is still the workspace.
    c = conn.create_connector(db, identity, "jira", str(admin_user["_id"]))
    assert c["connected_by_user_id"] == str(admin_user["_id"])
    assert c["owner_kind"] == "shared"
    assert c["owner_user_id"] is None
    # the admin's standing comes from their workspace role, not from having connected it.
    assert conn.can_use_connector(db, str(admin_user["_id"]), c, "read") is True


# ----------------------------------------------------------------------------------- cross-workspace / IDOR / non-member

def test_personal_connector_isolation_a_different_user_cannot_access_it(db):
    owner = _make_user(db)
    stranger = _make_user(db, "stranger@example.com")
    identity = _personal_identity(db, owner)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    with pytest.raises(conn.ConnectorNotFound):
        conn.get_connector_for_caller(db, str(stranger["_id"]), str(c["_id"]), "viewer")


def test_shared_workspace_connector_isolation_non_member_of_owning_workspace(db):
    owner_a = _make_user(db, "owner-a@example.com")
    owner_b = _make_user(db, "owner-b@example.com")
    workspace_a = ws.create_shared_workspace(db, owner_a, "A")
    ws.create_shared_workspace(db, owner_b, "B")
    identity_a = _shared_identity(db, owner_a, workspace_a)
    c = conn.create_connector(db, identity_a, "jira", str(owner_a["_id"]))
    with pytest.raises(conn.ConnectorNotFound):
        conn.get_connector_for_caller(db, str(owner_b["_id"]), str(c["_id"]), "viewer")


def test_cross_workspace_idor_a_real_admin_of_workspace_b_cannot_touch_workspace_as_connector(db):
    owner_a = _make_user(db, "owner-a@example.com")
    owner_b = _make_user(db, "owner-b@example.com")
    workspace_a = ws.create_shared_workspace(db, owner_a, "A")
    ws.create_shared_workspace(db, owner_b, "B")
    identity_a = _shared_identity(db, owner_a, workspace_a)
    c = conn.create_connector(db, identity_a, "jira", str(owner_a["_id"]))
    # owner_b is a genuine Owner -- but of a DIFFERENT workspace. Their own real role is irrelevant here.
    with pytest.raises(conn.ConnectorNotFound):
        conn.get_connector_for_caller(db, str(owner_b["_id"]), str(c["_id"]), "admin")


def test_malformed_connector_id_is_rejected_the_same_way_as_nonexistent(db):
    owner = _make_user(db)
    with pytest.raises(conn.ConnectorNotFound):
        conn.get_connector_for_caller(db, str(owner["_id"]), "not-a-real-id", "viewer")


# ----------------------------------------------------------------------------------- permission matrix: role-governed ops

def test_viewer_can_view_but_cannot_meet_admin_minimum(db):
    owner = _make_user(db)
    viewer_user = _make_user(db, "viewer@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(viewer_user["_id"]), "viewer", "owner")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))

    assert conn.get_connector_for_caller(db, str(viewer_user["_id"]), str(c["_id"]), "viewer")["_id"] == c["_id"]
    with pytest.raises(conn.ConnectorNotFound):
        conn.get_connector_for_caller(db, str(viewer_user["_id"]), str(c["_id"]), "admin")


def test_admin_can_create_configure_grant_and_revoke_without_any_explicit_grant(db):
    owner = _make_user(db)
    admin_user = _make_user(db, "admin@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(admin_user["_id"]), "admin", "owner")
    identity = _shared_identity(db, admin_user, workspace)
    c = conn.create_connector(db, identity, "jira", str(admin_user["_id"]))

    conn.update_display_name(db, c, "Admin Renamed")
    grant = conn.grant_permission(db, c["_id"], "role", "member", None, ["read"], str(admin_user["_id"]))
    assert grant["grantee_role"] == "member"
    conn.revoke_connector(db, c)
    assert db.connectors.find_one({"_id": c["_id"]})["status"] == "revoked"


def test_owner_has_the_same_access_as_admin_for_every_connector_operation(db):
    """No new Owner-exclusive connector operation exists in P3.2.3 -- deliberate symmetry (SS20.9)."""
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    conn.update_display_name(db, c, "Owner Renamed")
    grant = conn.grant_permission(db, c["_id"], "role", "viewer", None, ["read"], str(owner["_id"]))
    assert conn.revoke_permission(db, c["_id"], grant["_id"]) is True
    conn.revoke_connector(db, c)


# ----------------------------------------------------------------------------------- permission matrix: grant-governed "use"

def test_member_without_a_grant_cannot_use_the_connector(db):
    owner = _make_user(db)
    member_user = _make_user(db, "member@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(member_user["_id"]), "member", "owner")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    assert conn.can_use_connector(db, str(member_user["_id"]), c, "read") is False


def test_member_with_a_role_grant_can_use_the_granted_action_type_only(db):
    owner = _make_user(db)
    member_user = _make_user(db, "member@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(member_user["_id"]), "member", "owner")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    conn.grant_permission(db, c["_id"], "role", "member", None, ["read", "create"], str(owner["_id"]))
    assert conn.can_use_connector(db, str(member_user["_id"]), c, "read") is True
    assert conn.can_use_connector(db, str(member_user["_id"]), c, "create") is True
    assert conn.can_use_connector(db, str(member_user["_id"]), c, "update") is False


def test_member_with_a_user_specific_grant_can_use_it(db):
    owner = _make_user(db)
    member_user = _make_user(db, "member@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(member_user["_id"]), "member", "owner")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    conn.grant_permission(db, c["_id"], "user", None, str(member_user["_id"]), ["create"], str(owner["_id"]))
    assert conn.can_use_connector(db, str(member_user["_id"]), c, "create") is True


def test_viewer_can_never_use_a_connector_even_with_a_grant_somehow_present(db):
    owner = _make_user(db)
    viewer_user = _make_user(db, "viewer@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(viewer_user["_id"]), "viewer", "owner")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    conn.grant_permission(db, c["_id"], "user", None, str(viewer_user["_id"]), ["read"], str(owner["_id"]))
    assert conn.can_use_connector(db, str(viewer_user["_id"]), c, "read") is False


def test_privileged_action_is_never_usable_by_a_member_even_with_a_grant(db):
    owner = _make_user(db)
    member_user = _make_user(db, "member@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(member_user["_id"]), "member", "owner")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    with pytest.raises(conn.ConnectorGrantInvalid):
        conn.grant_permission(db, c["_id"], "role", "member", None, ["privileged"], str(owner["_id"]))
    assert conn.can_use_connector(db, str(member_user["_id"]), c, "privileged") is False


def test_owner_and_admin_satisfy_privileged_via_blanket_role_access(db):
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    assert conn.can_use_connector(db, str(owner["_id"]), c, "privileged") is True


def test_unknown_action_type_is_rejected_by_default_not_a_permissive_fallback(db):
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    assert conn.can_use_connector(db, str(owner["_id"]), c, "wire_money") is False


# ----------------------------------------------------------------------------------- grant validation / role escalation

def test_grant_rejects_owner_or_admin_as_grantee_role(db):
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    with pytest.raises(conn.ConnectorGrantInvalid):
        conn.grant_permission(db, c["_id"], "role", "admin", None, ["read"], str(owner["_id"]))
    with pytest.raises(conn.ConnectorGrantInvalid):
        conn.grant_permission(db, c["_id"], "role", "owner", None, ["read"], str(owner["_id"]))


def test_duplicate_grant_on_the_same_connector_and_grantee_raises_uncaught(db):
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    conn.grant_permission(db, c["_id"], "role", "member", None, ["read"], str(owner["_id"]))
    with pytest.raises(DuplicateKeyError):
        conn.grant_permission(db, c["_id"], "role", "member", None, ["create"], str(owner["_id"]))


def test_revoke_permission_is_scoped_to_its_own_connector(db):
    """A permission_id from a DIFFERENT connector can never be deleted through the wrong connector_id."""
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = _shared_identity(db, owner, workspace)
    c1 = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    c2 = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    grant = conn.grant_permission(db, c1["_id"], "role", "member", None, ["read"], str(owner["_id"]))
    assert conn.revoke_permission(db, c2["_id"], grant["_id"]) is False
    assert conn.revoke_permission(db, c1["_id"], grant["_id"]) is True


# ----------------------------------------------------------------------------------- credential-absence structural guard

def test_connector_schema_has_no_credential_shaped_field(db):
    owner = _make_user(db)
    identity = _personal_identity(db, owner)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    for key in c:
        assert not any(bad in key for bad in ("token", "secret", "credential", "key"))


# ----------------------------------------------------------------------------------- D2: dangling grant cleanup on member removal

def test_removing_a_member_deletes_only_their_own_grants_for_that_workspace(db):
    owner = _make_user(db)
    member_user = _make_user(db, "member@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(member_user["_id"]), "member", "owner")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    conn.grant_permission(db, c["_id"], "user", None, str(member_user["_id"]), ["read"], str(owner["_id"]))

    removed = conn.remove_member_and_invalidate_connector_grants(db, workspace["_id"], str(member_user["_id"]), "owner")
    assert removed is True
    assert db.connector_permissions.count_documents({"connector_id": c["_id"], "grantee_user_id": str(member_user["_id"])}) == 0


def test_removal_cleanup_does_not_touch_other_members_grants(db):
    owner = _make_user(db)
    leaving = _make_user(db, "leaving@example.com")
    staying = _make_user(db, "staying@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(leaving["_id"]), "member", "owner")
    ws.add_member(db, workspace["_id"], str(staying["_id"]), "member", "owner")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    conn.grant_permission(db, c["_id"], "user", None, str(leaving["_id"]), ["read"], str(owner["_id"]))
    conn.grant_permission(db, c["_id"], "user", None, str(staying["_id"]), ["read"], str(owner["_id"]))

    conn.remove_member_and_invalidate_connector_grants(db, workspace["_id"], str(leaving["_id"]), "owner")
    assert db.connector_permissions.count_documents({"connector_id": c["_id"], "grantee_user_id": str(staying["_id"])}) == 1


def test_removal_cleanup_does_not_touch_grants_in_other_workspaces(db):
    owner = _make_user(db)
    shared_user = _make_user(db, "shared@example.com")
    workspace_a = ws.create_shared_workspace(db, owner, "A")
    workspace_b = ws.create_shared_workspace(db, owner, "B")
    ws.add_member(db, workspace_a["_id"], str(shared_user["_id"]), "member", "owner")
    ws.add_member(db, workspace_b["_id"], str(shared_user["_id"]), "member", "owner")
    c_a = conn.create_connector(db, _shared_identity(db, owner, workspace_a), "jira", str(owner["_id"]))
    c_b = conn.create_connector(db, _shared_identity(db, owner, workspace_b), "jira", str(owner["_id"]))
    conn.grant_permission(db, c_a["_id"], "user", None, str(shared_user["_id"]), ["read"], str(owner["_id"]))
    conn.grant_permission(db, c_b["_id"], "user", None, str(shared_user["_id"]), ["read"], str(owner["_id"]))

    conn.remove_member_and_invalidate_connector_grants(db, workspace_a["_id"], str(shared_user["_id"]), "owner")
    assert db.connector_permissions.count_documents({"connector_id": c_a["_id"]}) == 0
    assert db.connector_permissions.count_documents({"connector_id": c_b["_id"]}) == 1  # workspace B untouched


def test_removal_cleanup_preserves_role_based_grants(db):
    owner = _make_user(db)
    member_user = _make_user(db, "member@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(member_user["_id"]), "member", "owner")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    conn.grant_permission(db, c["_id"], "role", "member", None, ["read"], str(owner["_id"]))

    conn.remove_member_and_invalidate_connector_grants(db, workspace["_id"], str(member_user["_id"]), "owner")
    assert db.connector_permissions.count_documents({"connector_id": c["_id"], "grantee_kind": "role"}) == 1


def test_removal_cleanup_preserves_connector_ownership_and_records(db):
    owner = _make_user(db)
    member_user = _make_user(db, "member@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(member_user["_id"]), "member", "owner")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    conn.grant_permission(db, c["_id"], "user", None, str(member_user["_id"]), ["read"], str(owner["_id"]))

    conn.remove_member_and_invalidate_connector_grants(db, workspace["_id"], str(member_user["_id"]), "owner")
    still_there = db.connectors.find_one({"_id": c["_id"]})
    assert still_there is not None
    assert still_there["status"] == "needs_reauth"  # unrevoked -- a membership change never touches the connector itself


def test_repeated_cleanup_is_safe(db):
    owner = _make_user(db)
    member_user = _make_user(db, "member@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(member_user["_id"]), "member", "owner")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    conn.grant_permission(db, c["_id"], "user", None, str(member_user["_id"]), ["read"], str(owner["_id"]))

    first = conn.invalidate_connector_grants_for_member(db, workspace["_id"], str(member_user["_id"]))
    second = conn.invalidate_connector_grants_for_member(db, workspace["_id"], str(member_user["_id"]))
    assert first == 1
    assert second == 0  # already gone -- no error, no negative count


def test_removal_cleanup_is_skipped_when_remove_member_raises(db):
    """The Owner can never be removed -- remove_member_and_invalidate_connector_grants must propagate that
    exception unchanged and must not attempt any cleanup (nothing was confirmed removed)."""
    owner = _make_user(db)
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    conn.grant_permission(db, c["_id"], "user", None, str(owner["_id"]), ["read"], str(owner["_id"]))

    with pytest.raises(ws.WorkspaceOwnerRemovalRefused):
        conn.remove_member_and_invalidate_connector_grants(db, workspace["_id"], str(owner["_id"]), "owner")
    # the Owner's own grant (an edge case, but a real stored row) must survive -- cleanup never ran.
    assert db.connector_permissions.count_documents({"connector_id": c["_id"]}) == 1


def test_removal_cleanup_is_skipped_when_nothing_was_a_member(db):
    owner = _make_user(db)
    stranger = _make_user(db, "stranger@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    removed = conn.remove_member_and_invalidate_connector_grants(db, workspace["_id"], str(stranger["_id"]), "owner")
    assert removed is False


def test_cleanup_failure_after_successful_removal_does_not_restore_membership_and_is_logged(db, monkeypatch, caplog):
    """If the cleanup step itself fails, the already-successful membership removal must stand -- there is
    no mechanism to restore it, and the failure must be logged for later investigation/retry."""
    owner = _make_user(db)
    member_user = _make_user(db, "member@example.com")
    workspace = ws.create_shared_workspace(db, owner, "Engineering")
    ws.add_member(db, workspace["_id"], str(member_user["_id"]), "member", "owner")
    identity = _shared_identity(db, owner, workspace)
    c = conn.create_connector(db, identity, "jira", str(owner["_id"]))
    conn.grant_permission(db, c["_id"], "user", None, str(member_user["_id"]), ["read"], str(owner["_id"]))

    def _boom(*a, **kw):
        raise RuntimeError("simulated cleanup failure")

    monkeypatch.setattr(conn, "invalidate_connector_grants_for_member", _boom)
    with caplog.at_level("ERROR", logger="scriptliv.workspaces"):
        removed = conn.remove_member_and_invalidate_connector_grants(db, workspace["_id"], str(member_user["_id"]), "owner")

    assert removed is True  # membership removal itself succeeded and is NOT undone
    assert db.workspace_memberships.count_documents(
        {"workspace_id": workspace["_id"], "user_id": str(member_user["_id"])}) == 0
    assert "connector_grant_cleanup_failed" in caplog.text
    assert str(workspace["_id"]) in caplog.text or str(workspace["_id"]) == caplog.text  # ids present
    assert "RuntimeError" in caplog.text
    assert "simulated cleanup failure" not in caplog.text  # only the exception TYPE is logged, not its message/content
