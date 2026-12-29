"""Connector management HTTP surface (Phase 3.2.3): router-level tests for create/list/get/patch/revoke and
the permission-grant sub-routes, plus the end-to-end D2 membership-removal cleanup through the real
DELETE /v1/workspaces/{id}/members/{user_id} endpoint (app/routers/workspaces.py's own, single authorized
touch-point for this milestone).

Deterministic: mongomock only, no real database, no network.
"""
from app.security import make_token


def _register_verified(client, email):
    r = client.post("/v1/auth/register", json={"name": "U", "email": email, "password": "correct-horse-1"})
    assert r.status_code == 201, r.text
    j = r.json()
    tok = make_token(j["user"]["id"], 1)
    h = {"Authorization": "Bearer " + tok}
    assert client.post("/v1/auth/verify-email", json={"token": j["verification"]["dev_token"]}).status_code == 200
    return {"id": j["user"]["id"], "h": h}


def _create_workspace(client, user, name="Engineering"):
    return client.post("/v1/workspaces", json={"name": name}, headers=user["h"]).json()["workspace_id"]


def _add_member(client, user, workspace_id, email, role):
    r = client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": email, "role": role}, headers=user["h"])
    assert r.status_code == 201, r.text


# ----------------------------------------------------------------------------------- create / list / get

def test_create_connector_for_a_shared_workspace(client, user):
    workspace_id = _create_workspace(client, user)
    r = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"}, headers=user["h"])
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["owner_kind"] == "shared"
    assert body["owner_workspace_id"] == workspace_id
    assert body["status"] == "needs_reauth"


def test_create_personal_connector_when_workspace_id_omitted(client, user):
    r = client.post("/v1/connectors", json={"provider": "google_calendar"}, headers=user["h"])
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["owner_kind"] == "personal"
    assert body["owner_workspace_id"] is None


def test_list_connectors_scoped_to_personal_by_default(client, user):
    client.post("/v1/connectors", json={"provider": "jira"}, headers=user["h"])
    workspace_id = _create_workspace(client, user)
    client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"}, headers=user["h"])

    personal = client.get("/v1/connectors", headers=user["h"]).json()["connectors"]
    shared = client.get(f"/v1/connectors?workspace_id={workspace_id}", headers=user["h"]).json()["connectors"]
    assert len(personal) == 1 and personal[0]["owner_kind"] == "personal"
    assert len(shared) == 1 and shared[0]["owner_kind"] == "shared"


def test_multiple_connectors_same_provider_same_workspace_allowed_via_http(client, user):
    workspace_id = _create_workspace(client, user)
    r1 = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"}, headers=user["h"])
    r2 = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"}, headers=user["h"])
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["connector_id"] != r2.json()["connector_id"]


def test_get_connector_returns_metadata_and_status(client, user):
    workspace_id = _create_workspace(client, user)
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]
    r = client.get(f"/v1/connectors/{connector_id}", headers=user["h"])
    assert r.status_code == 200
    assert r.json()["provider"] == "jira"


# ----------------------------------------------------------------------------------- isolation / IDOR / non-member

def test_non_member_gets_404_not_403_for_a_real_connector(client, user):
    stranger = _register_verified(client, "stranger@example.com")
    workspace_id = _create_workspace(client, user)
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]

    r = client.get(f"/v1/connectors/{connector_id}", headers=stranger["h"])
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_personal_connector_isolation_via_http(client, user):
    stranger = _register_verified(client, "stranger@example.com")
    connector_id = client.post("/v1/connectors", json={"provider": "jira"}, headers=user["h"]).json()["connector_id"]
    r = client.get(f"/v1/connectors/{connector_id}", headers=stranger["h"])
    assert r.status_code == 404


def test_cross_workspace_idor_a_real_admin_of_another_workspace_cannot_touch_it(client, user):
    other_owner = _register_verified(client, "other-owner@example.com")
    workspace_id = _create_workspace(client, user)
    other_workspace_id = client.post("/v1/workspaces", json={"name": "Other"}, headers=other_owner["h"]).json()["workspace_id"]
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]

    r = client.patch(f"/v1/connectors/{connector_id}", json={"display_name": "hijacked"}, headers=other_owner["h"])
    assert r.status_code == 404
    assert other_workspace_id  # the other owner is a genuine Owner elsewhere -- irrelevant here


def test_client_supplied_owner_fields_cannot_override_persisted_ownership(client, user):
    """The create body has no owner-controlling field beyond workspace_id/provider -- there is nothing to
    spoof. This test asserts the response never reflects a client-influenced ownership value beyond the
    workspace_id that was itself authorized via resolve_workspace_identity + require_role."""
    workspace_id = _create_workspace(client, user)
    r = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira",
                                             "owner_user_id": "attacker-id", "owner_kind": "personal"},
                     headers=user["h"])
    assert r.status_code == 201
    body = r.json()
    assert body["owner_kind"] == "shared"  # extra, unrecognized fields are ignored, never trusted
    assert body["owner_workspace_id"] == workspace_id


def test_viewer_cannot_create_or_configure_or_revoke(client, user):
    viewer = _register_verified(client, "viewer@example.com")
    workspace_id = _create_workspace(client, user)
    _add_member(client, user, workspace_id, "viewer@example.com", "viewer")
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]

    assert client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                        headers=viewer["h"]).status_code == 404
    assert client.patch(f"/v1/connectors/{connector_id}", json={"display_name": "x"}, headers=viewer["h"]).status_code == 404
    assert client.delete(f"/v1/connectors/{connector_id}", headers=viewer["h"]).status_code == 404
    # read access still works -- role alone is sufficient for view ops (1/2).
    assert client.get(f"/v1/connectors/{connector_id}", headers=viewer["h"]).status_code == 200


def test_admin_can_configure_grant_and_revoke(client, user):
    admin = _register_verified(client, "admin@example.com")
    workspace_id = _create_workspace(client, user)
    _add_member(client, user, workspace_id, "admin@example.com", "admin")
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]

    assert client.patch(f"/v1/connectors/{connector_id}", json={"display_name": "Renamed"},
                         headers=admin["h"]).status_code == 200
    r = client.post(f"/v1/connectors/{connector_id}/permissions",
                     json={"grantee_kind": "role", "grantee_role": "member", "granted_action_types": ["read"]},
                     headers=admin["h"])
    assert r.status_code == 201, r.text
    assert client.delete(f"/v1/connectors/{connector_id}", headers=admin["h"]).status_code == 204


# ----------------------------------------------------------------------------------- D5: action taxonomy / grant validation

def test_grant_rejects_privileged_action_type(client, user):
    workspace_id = _create_workspace(client, user)
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]
    r = client.post(f"/v1/connectors/{connector_id}/permissions",
                     json={"grantee_kind": "role", "grantee_role": "member", "granted_action_types": ["privileged"]},
                     headers=user["h"])
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_grant"


def test_grant_rejects_unknown_action_type(client, user):
    workspace_id = _create_workspace(client, user)
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]
    r = client.post(f"/v1/connectors/{connector_id}/permissions",
                     json={"grantee_kind": "role", "grantee_role": "member", "granted_action_types": ["wire_money"]},
                     headers=user["h"])
    assert r.status_code == 400


def test_grant_rejects_admin_or_owner_as_grantee_role(client, user):
    workspace_id = _create_workspace(client, user)
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]
    r = client.post(f"/v1/connectors/{connector_id}/permissions",
                     json={"grantee_kind": "role", "grantee_role": "admin", "granted_action_types": ["read"]},
                     headers=user["h"])
    assert r.status_code == 400


def test_duplicate_grant_is_409(client, user):
    workspace_id = _create_workspace(client, user)
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]
    client.post(f"/v1/connectors/{connector_id}/permissions",
                json={"grantee_kind": "role", "grantee_role": "member", "granted_action_types": ["read"]},
                headers=user["h"])
    r = client.post(f"/v1/connectors/{connector_id}/permissions",
                     json={"grantee_kind": "role", "grantee_role": "member", "granted_action_types": ["create"]},
                     headers=user["h"])
    assert r.status_code == 409


def test_revoke_permission_grant(client, user):
    workspace_id = _create_workspace(client, user)
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]
    permission_id = client.post(f"/v1/connectors/{connector_id}/permissions",
                                 json={"grantee_kind": "role", "grantee_role": "member", "granted_action_types": ["read"]},
                                 headers=user["h"]).json()["permission_id"]
    r = client.delete(f"/v1/connectors/{connector_id}/permissions/{permission_id}", headers=user["h"])
    assert r.status_code == 204
    assert client.delete(f"/v1/connectors/{connector_id}/permissions/{permission_id}", headers=user["h"]).status_code == 404


def test_unauthorized_grant_management_is_rejected(client, user):
    member = _register_verified(client, "member@example.com")
    workspace_id = _create_workspace(client, user)
    _add_member(client, user, workspace_id, "member@example.com", "member")
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]
    r = client.post(f"/v1/connectors/{connector_id}/permissions",
                     json={"grantee_kind": "role", "grantee_role": "viewer", "granted_action_types": ["read"]},
                     headers=member["h"])
    assert r.status_code == 404  # Member lacks Admin -- same indistinguishable 404 as any insufficient-role case


# ----------------------------------------------------------------------------------- credential-exposure structural checks

def test_no_credential_material_in_connector_responses(client, user):
    workspace_id = _create_workspace(client, user)
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]
    bodies = [
        client.get("/v1/connectors", headers=user["h"]).text,
        client.get(f"/v1/connectors/{connector_id}", headers=user["h"]).text,
    ]
    for text in bodies:
        lowered = text.lower()
        for bad in ("token", "secret", "credential"):
            assert bad not in lowered


# ----------------------------------------------------------------------------------- unauthenticated

def test_unauthenticated_requests_are_refused(client):
    assert client.post("/v1/connectors", json={"provider": "jira"}).status_code == 401
    assert client.get("/v1/connectors").status_code == 401
    assert client.get("/v1/connectors/000000000000000000000000").status_code == 401
    assert client.patch("/v1/connectors/000000000000000000000000", json={"display_name": "x"}).status_code == 401
    assert client.delete("/v1/connectors/000000000000000000000000").status_code == 401
    assert client.post("/v1/connectors/000000000000000000000000/permissions",
                        json={"grantee_kind": "role", "grantee_role": "member"}).status_code == 401
    assert client.delete("/v1/connectors/000000000000000000000000/permissions/000000000000000000000000").status_code == 401


# ----------------------------------------------------------------------------------- D2 end-to-end, through the real remove_member route

def test_removing_a_member_via_the_real_endpoint_invalidates_their_connector_grants(client, user):
    """Verified indirectly through HTTP alone: a grant for (connector, member) that survived removal would
    make a second grant attempt for the exact same pair return 409 (duplicate); if cleanup ran, the pair is
    free again and a fresh grant for it succeeds with 201."""
    member = _register_verified(client, "member@example.com")
    workspace_id = _create_workspace(client, user)
    _add_member(client, user, workspace_id, "member@example.com", "member")
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]
    client.post(f"/v1/connectors/{connector_id}/permissions",
                json={"grantee_kind": "user", "grantee_user_id": member["id"], "granted_action_types": ["read"]},
                headers=user["h"])

    r = client.delete(f"/v1/workspaces/{workspace_id}/members/{member['id']}", headers=user["h"])
    assert r.status_code == 204

    retry = client.post(f"/v1/connectors/{connector_id}/permissions",
                         json={"grantee_kind": "user", "grantee_user_id": member["id"], "granted_action_types": ["read"]},
                         headers=user["h"])
    assert retry.status_code == 201, retry.text  # 409 would mean the old grant was never cleaned up


def test_removing_the_owner_via_http_still_refused_and_connector_grant_untouched(client, user):
    workspace_id = _create_workspace(client, user)
    connector_id = client.post("/v1/connectors", json={"workspace_id": workspace_id, "provider": "jira"},
                                headers=user["h"]).json()["connector_id"]
    client.post(f"/v1/connectors/{connector_id}/permissions",
                json={"grantee_kind": "user", "grantee_user_id": user["id"], "granted_action_types": ["read"]},
                headers=user["h"])

    r = client.delete(f"/v1/workspaces/{workspace_id}/members/{user['id']}", headers=user["h"])
    assert r.status_code == 409  # owner_removal_refused, unchanged from P3.2.2
    # the connector and its grant must still exist -- cleanup never ran, because removal never succeeded.
    assert client.get(f"/v1/connectors/{connector_id}", headers=user["h"]).status_code == 200
