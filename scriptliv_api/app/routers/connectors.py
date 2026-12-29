"""Connector management HTTP surface (Phase 3.2.3): connector metadata, ownership, and permission-grant
CRUD only. Thin by design -- all real logic (ownership resolution, role/grant authorization) lives in
app/connectors.py and app/workspaces.py; this file only translates HTTP <-> those modules, the same split
every other router in this codebase already keeps for its own domain.

Owner-approved scope (D4, 2026-12-12): this router ships in P3.2.3. Every connector it creates starts and
stays "needs_reauth" -- nothing in this codebase can move one to "active" yet (P3.2.5, excluded here).

Not implemented here, deliberately (docs/phase3_workflow_integrations/phase3_2_implementation_plan.md
SS20.6/SS20.12): any OAuth flow or callback, token exchange/refresh, encrypted credential storage, or any
route for operation 3 ("use a connector") -- there is no concrete action to perform yet (P3.3/P3.4's own
job). `app.connectors.can_use_connector` is the data-layer primitive those future milestones call instead
of a route here. `PATCH /{connector_id}`'s body is scoped to `display_name` ONLY -- the one configuration
field this milestone has a decided meaning for (D1); no provider-specific configuration field is invented
here, per the approved plan's own instruction not to invent provider capabilities before that provider's
integration is authorized.
"""
from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

from .. import connectors as conn
from .. import workspaces as ws
from ..deps import current_user, db_dep

router = APIRouter(prefix="/v1/connectors", tags=["connectors"])


def _err(status, code, message):
    raise HTTPException(status, {"code": code, "message": message})


def _not_found():
    # Deliberately the SAME response for "connector doesn't exist" and "you're not authorized for it" --
    # see app/connectors.py::ConnectorNotFound's own docstring and SS18.1/SS20.6.
    _err(404, "not_found", "Connector not found.")


def _resolve_identity(db, user, workspace_id: str | None) -> ws.WorkspaceIdentity:
    try:
        return ws.resolve_workspace_identity(db, user, workspace_id)
    except ws.WorkspaceNotFound:
        _not_found()


def _require_connector(db, user, connector_id: str, min_role: str) -> dict:
    try:
        return conn.get_connector_for_caller(db, str(user["_id"]), connector_id, min_role)
    except conn.ConnectorNotFound:
        _not_found()


def _connector_view(c: dict) -> dict:
    """Explicit allowlist, never a blocklist -- a future field added to the `connectors` collection (e.g.
    by P3.2.4) is invisible here unless deliberately added, the structural guard against ever leaking
    credential material through this response (SS20.6/SS20.9)."""
    return {
        "connector_id": str(c["_id"]),
        "provider": c["provider"],
        "display_name": c.get("display_name", c["provider"]),
        "owner_kind": c["owner_kind"],
        "owner_workspace_id": str(c["owner_workspace_id"]) if c.get("owner_workspace_id") else None,
        "status": c["status"],
        "connected_by_user_id": c["connected_by_user_id"],
        "created_at": c["created_at"],
        "revoked_at": c.get("revoked_at"),
    }


def _permission_view(p: dict) -> dict:
    return {
        "permission_id": str(p["_id"]),
        "connector_id": str(p["connector_id"]),
        "grantee_kind": p["grantee_kind"],
        "grantee_role": p.get("grantee_role"),
        "grantee_user_id": p.get("grantee_user_id"),
        "granted_action_types": p["granted_action_types"],
        "granted_by_user_id": p["granted_by_user_id"],
        "created_at": p["created_at"],
    }


class CreateConnectorIn(BaseModel):
    workspace_id: str | None = None
    provider: str = Field(min_length=1, max_length=60)
    display_name: str | None = Field(default=None, min_length=1, max_length=120)


@router.post("", status_code=201)
def create_connector(body: CreateConnectorIn, user=Depends(current_user), db=Depends(db_dep)):
    identity = _resolve_identity(db, user, body.workspace_id)
    try:
        ws.require_role(db, identity, "admin")
    except ws.WorkspaceAccessDenied:
        _not_found()
    connector = conn.create_connector(db, identity, body.provider, str(user["_id"]), body.display_name)
    return _connector_view(connector)


@router.get("")
def list_connectors(workspace_id: str | None = Query(default=None), user=Depends(current_user), db=Depends(db_dep)):
    identity = _resolve_identity(db, user, workspace_id)
    try:
        ws.require_role(db, identity, "viewer")
    except ws.WorkspaceAccessDenied:
        _not_found()
    return {"connectors": [_connector_view(c) for c in conn.list_connectors_for_identity(db, identity)]}


@router.get("/{connector_id}")
def get_connector(connector_id: str, user=Depends(current_user), db=Depends(db_dep)):
    connector = _require_connector(db, user, connector_id, "viewer")
    return _connector_view(connector)


class PatchConnectorIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)


@router.patch("/{connector_id}")
def patch_connector(connector_id: str, body: PatchConnectorIn, user=Depends(current_user), db=Depends(db_dep)):
    connector = _require_connector(db, user, connector_id, "admin")
    conn.update_display_name(db, connector, body.display_name)
    return _connector_view({**connector, "display_name": body.display_name})


@router.delete("/{connector_id}", status_code=204)
def revoke_connector(connector_id: str, user=Depends(current_user), db=Depends(db_dep)):
    connector = _require_connector(db, user, connector_id, "admin")
    conn.revoke_connector(db, connector)
    return None


class GrantPermissionIn(BaseModel):
    grantee_kind: str
    grantee_role: str | None = None
    grantee_user_id: str | None = None
    granted_action_types: list[str] = Field(default_factory=list)


@router.post("/{connector_id}/permissions", status_code=201)
def grant_permission(connector_id: str, body: GrantPermissionIn, user=Depends(current_user), db=Depends(db_dep)):
    connector = _require_connector(db, user, connector_id, "admin")
    try:
        grant = conn.grant_permission(db, connector["_id"], body.grantee_kind, body.grantee_role,
                                       body.grantee_user_id, body.granted_action_types, str(user["_id"]))
    except conn.ConnectorGrantInvalid as e:
        _err(400, "invalid_grant", str(e))
    except DuplicateKeyError:
        _err(409, "duplicate_grant", "That grantee already has a permission grant on this connector.")
    return _permission_view(grant)


@router.delete("/{connector_id}/permissions/{permission_id}", status_code=204)
def revoke_permission_grant(connector_id: str, permission_id: str, user=Depends(current_user), db=Depends(db_dep)):
    connector = _require_connector(db, user, connector_id, "admin")
    try:
        pid = ObjectId(permission_id)
    except (InvalidId, TypeError):
        _not_found()
        return None
    if not conn.revoke_permission(db, connector["_id"], pid):
        _err(404, "not_found", "That permission grant does not exist on this connector.")
    return None
