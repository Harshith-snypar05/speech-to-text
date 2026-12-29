"""Workspace management HTTP surface (Phase 3.2.2): create a shared workspace, list the caller's own
shared workspaces, add/remove members. Thin by design -- all real logic (identity resolution, role
checking, data integrity) lives in app/workspaces.py; this file only translates HTTP <-> that module,
the same split every other router in this codebase already keeps for its own domain.

Owner-approved policy (P3.2.2 remediation): only the Owner may grant or remove the Admin role; an Admin may
grant/remove Member or Viewer but not Admin. A prohibited role operation from an authenticated Admin who IS
a real member returns 403 -- never the 404 reserved for non-members/nonexistent workspaces, since the
member already knows the workspace exists and nothing is leaked by telling them this specific action needs
the Owner.

Not implemented here, deliberately (see docs/phase3_workflow_integrations/phase3_2_implementation_plan.md
SS18.4/SS18.6): voluntary self-removal by a non-Admin member ("leave this workspace"), invitation delivery
(email/notification), and ownership transfer. An Admin removing themself is now also refused (the Owner-only
Admin-removal rule applies uniformly, with no "is this the caller" special case), so self-removal is out of
scope for every role, not just a disclosed side effect of Member/Viewer being excluded from this endpoint.
"""
from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from pymongo.errors import DuplicateKeyError

from .. import connectors as conn
from .. import workspaces as ws
from ..deps import current_user, db_dep

router = APIRouter(prefix="/v1/workspaces", tags=["workspaces"])


def _err(status, code, message):
    raise HTTPException(status, {"code": code, "message": message})


def _not_found():
    # Deliberately the SAME response for "workspace doesn't exist" and "you're not a member of it" -- see
    # app/workspaces.py::WorkspaceAccessDenied's own docstring and implementation plan SS18.1.
    _err(404, "not_found", "Workspace not found.")


def _require(db, user, workspace_id: str, min_role: str) -> tuple[ObjectId, str]:
    """Resolve + authorize in one step, returning the already-validated workspace ObjectId and the caller's
    own effective role (needed by the Owner-only Admin grant/removal policy below) so callers never
    re-parse an id or re-read a membership that this function has already confirmed."""
    try:
        identity = ws.resolve_workspace_identity(db, user, workspace_id)
    except ws.WorkspaceNotFound:
        _not_found()
    try:
        membership = ws.require_role(db, identity, min_role)
    except ws.WorkspaceAccessDenied:
        _not_found()
    return identity.workspace_doc_id, membership["role"]


class CreateWorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.post("", status_code=201)
def create_workspace(body: CreateWorkspaceIn, user=Depends(current_user), db=Depends(db_dep)):
    workspace = ws.create_shared_workspace(db, user, body.name)
    return {"workspace_id": str(workspace["_id"]), "name": workspace["name"], "role": "owner"}


@router.get("")
def list_workspaces(user=Depends(current_user), db=Depends(db_dep)):
    return {"workspaces": ws.list_memberships_for_user(db, str(user["_id"]))}


class AddMemberIn(BaseModel):
    email: str
    role: str = Field(default="member")


@router.post("/{workspace_id}/members", status_code=201)
def add_member(workspace_id: str, body: AddMemberIn, user=Depends(current_user), db=Depends(db_dep)):
    oid, caller_role = _require(db, user, workspace_id, "admin")
    target = db.users.find_one({"email": body.email.lower()})
    if not target:
        _err(404, "user_not_found", "No account with that email.")
    try:
        ws.add_member(db, oid, str(target["_id"]), body.role, caller_role)
    except ValueError:
        _err(400, "invalid_role", "role must be one of: admin, member, viewer.")
    except ws.WorkspaceGrantNotAllowed:
        _err(403, "owner_required", "Only the workspace Owner can grant the Admin role.")
    except DuplicateKeyError:
        _err(409, "already_a_member", "That user is already a member of this workspace.")
    return {"workspace_id": workspace_id, "user_id": str(target["_id"]), "role": body.role}


@router.delete("/{workspace_id}/members/{user_id}", status_code=204)
def remove_member(workspace_id: str, user_id: str, user=Depends(current_user), db=Depends(db_dep)):
    oid, caller_role = _require(db, user, workspace_id, "admin")
    try:
        # D2 (OWNER APPROVED 2026-12-12, P3.2.3): also invalidates the removed member's own connector
        # grants in this workspace. Calls app/workspaces.py::remove_member unmodified -- see
        # app/connectors.py::remove_member_and_invalidate_connector_grants's own docstring.
        removed = conn.remove_member_and_invalidate_connector_grants(db, oid, user_id, caller_role)
    except ws.WorkspaceOwnerRemovalRefused:
        _err(409, "owner_removal_refused", "The workspace Owner cannot be removed.")
        return None
    except ws.WorkspaceRemovalNotAllowed:
        _err(403, "owner_required", "Only the workspace Owner can remove an Admin.")
        return None
    if not removed:
        _err(404, "not_found", "That user is not a member of this workspace.")
    return None
