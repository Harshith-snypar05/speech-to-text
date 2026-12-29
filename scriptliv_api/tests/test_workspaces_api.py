"""Workspace management HTTP surface (Phase 3.2.2): router-level tests for create/list/add-member/
remove-member, and specifically the "a non-member and a nonexistent workspace look identical" house
convention end to end (app/routers/sessions.py::_owned's pattern, extended to workspaces).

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


def test_create_workspace_makes_the_creator_the_owner(client, user):
    r = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"])
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["role"] == "owner"
    assert body["name"] == "Engineering"


def test_list_workspaces_shows_a_created_workspace(client, user):
    client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"])
    r = client.get("/v1/workspaces", headers=user["h"])
    assert r.status_code == 200
    assert [w["name"] for w in r.json()["workspaces"]] == ["Engineering"]


def test_admin_can_add_a_member_by_email(client, user):
    other = _register_verified(client, "member@example.com")
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]

    r = client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "member@example.com", "role": "viewer"},
                     headers=user["h"])
    assert r.status_code == 201, r.text
    assert r.json()["role"] == "viewer"

    rows = client.get("/v1/workspaces", headers=other["h"]).json()["workspaces"]
    assert [w["role"] for w in rows] == ["viewer"]


def test_non_member_gets_404_not_403_for_a_real_existing_workspace(client, user):
    stranger = _register_verified(client, "stranger@example.com")
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]

    r = client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "whoever@example.com"}, headers=stranger["h"])
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


def test_viewer_cannot_add_members_gets_404_not_403(client, user):
    viewer = _register_verified(client, "viewer@example.com")
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]
    client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "viewer@example.com", "role": "viewer"},
                headers=user["h"])

    r = client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "someone-else@example.com"},
                     headers=viewer["h"])
    assert r.status_code == 404  # insufficient role -> the same 404 as not-a-member-at-all


def test_unknown_email_on_add_member_is_a_distinct_user_not_found(client, user):
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]
    r = client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "nobody@example.com"}, headers=user["h"])
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "user_not_found"  # distinct from the workspace-level not_found code


def test_duplicate_add_member_is_409(client, user):
    _register_verified(client, "member@example.com")
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]
    client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "member@example.com"}, headers=user["h"])

    r = client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "member@example.com"}, headers=user["h"])
    assert r.status_code == 409


def test_invalid_role_on_add_member_is_400(client, user):
    _register_verified(client, "member@example.com")
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]

    r = client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "member@example.com", "role": "owner"},
                     headers=user["h"])
    assert r.status_code == 400


def test_admin_can_remove_a_member(client, user):
    other = _register_verified(client, "member@example.com")
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]
    client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "member@example.com"}, headers=user["h"])

    r = client.delete(f"/v1/workspaces/{workspace_id}/members/{other['id']}", headers=user["h"])
    assert r.status_code == 204
    assert client.get("/v1/workspaces", headers=other["h"]).json()["workspaces"] == []


def test_removing_the_owner_is_refused(client, user):
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]
    r = client.delete(f"/v1/workspaces/{workspace_id}/members/{user['id']}", headers=user["h"])
    assert r.status_code == 409


def test_removing_a_nonexistent_member_is_404(client, user):
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]
    r = client.delete(f"/v1/workspaces/{workspace_id}/members/000000000000000000000000", headers=user["h"])
    assert r.status_code == 404


def test_unauthenticated_requests_are_refused(client):
    assert client.post("/v1/workspaces", json={"name": "x"}).status_code == 401
    assert client.get("/v1/workspaces").status_code == 401


# ----------------------------------------------------------------------------------- P3.2.2 remediation: Owner-only Admin grant/removal

def test_owner_grants_admin_successfully(client, user):
    other = _register_verified(client, "admin-target@example.com")
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]

    r = client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "admin-target@example.com", "role": "admin"},
                     headers=user["h"])
    assert r.status_code == 201, r.text
    assert r.json()["role"] == "admin"


def test_admin_cannot_grant_admin(client, user):
    admin = _register_verified(client, "admin@example.com")
    target = _register_verified(client, "target@example.com")
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]
    client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "admin@example.com", "role": "admin"},
                headers=user["h"])

    r = client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "target@example.com", "role": "admin"},
                     headers=admin["h"])
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "owner_required"


def test_admin_can_grant_member_and_viewer(client, user):
    admin = _register_verified(client, "admin@example.com")
    member_target = _register_verified(client, "member-target@example.com")
    viewer_target = _register_verified(client, "viewer-target@example.com")
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]
    client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "admin@example.com", "role": "admin"},
                headers=user["h"])

    r1 = client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "member-target@example.com", "role": "member"},
                      headers=admin["h"])
    r2 = client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "viewer-target@example.com", "role": "viewer"},
                      headers=admin["h"])
    assert r1.status_code == 201 and r1.json()["role"] == "member"
    assert r2.status_code == 201 and r2.json()["role"] == "viewer"


def test_owner_can_remove_an_admin(client, user):
    admin = _register_verified(client, "admin@example.com")
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]
    client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "admin@example.com", "role": "admin"},
                headers=user["h"])

    r = client.delete(f"/v1/workspaces/{workspace_id}/members/{admin['id']}", headers=user["h"])
    assert r.status_code == 204


def test_admin_cannot_remove_another_admin(client, user):
    admin_one = _register_verified(client, "admin-one@example.com")
    admin_two = _register_verified(client, "admin-two@example.com")
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]
    client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "admin-one@example.com", "role": "admin"},
                headers=user["h"])
    client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "admin-two@example.com", "role": "admin"},
                headers=user["h"])

    r = client.delete(f"/v1/workspaces/{workspace_id}/members/{admin_two['id']}", headers=admin_one["h"])
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "owner_required"


def test_admin_can_remove_member_and_viewer(client, user):
    admin = _register_verified(client, "admin@example.com")
    member_target = _register_verified(client, "member-target@example.com")
    viewer_target = _register_verified(client, "viewer-target@example.com")
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]
    client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "admin@example.com", "role": "admin"},
                headers=user["h"])
    client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "member-target@example.com", "role": "member"},
                headers=user["h"])
    client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "viewer-target@example.com", "role": "viewer"},
                headers=user["h"])

    r1 = client.delete(f"/v1/workspaces/{workspace_id}/members/{member_target['id']}", headers=admin["h"])
    r2 = client.delete(f"/v1/workspaces/{workspace_id}/members/{viewer_target['id']}", headers=admin["h"])
    assert r1.status_code == 204
    assert r2.status_code == 204


def test_owner_still_cannot_be_removed_after_remediation(client, user):
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]
    r = client.delete(f"/v1/workspaces/{workspace_id}/members/{user['id']}", headers=user["h"])
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "owner_removal_refused"


def test_unauthenticated_requests_to_member_management_endpoints_are_refused(client, user):
    workspace_id = client.post("/v1/workspaces", json={"name": "Engineering"}, headers=user["h"]).json()["workspace_id"]
    assert client.post(f"/v1/workspaces/{workspace_id}/members", json={"email": "x@example.com"}).status_code == 401
    assert client.delete(f"/v1/workspaces/{workspace_id}/members/{user['id']}").status_code == 401
