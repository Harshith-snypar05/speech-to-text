"""P3.3 Workstream D (OWNER AUTHORIZED 2026-12-29) -- HTTP routes for ActionProposal generation and
inspection ONLY. No approval route, no execution route, no transition route exists in this file, and none
is planned until P3.4's own separate authorization. Every response this module returns reflects a document
whose `status` is `"pending_approval"` -- there is no handler here that can change it."""
from fastapi import APIRouter, Body, Depends, HTTPException

from .. import action_proposals
from ..deps import current_user, db_dep

router = APIRouter(prefix="/v1", tags=["action-proposals"])


def _err(status, code, message):
    raise HTTPException(status, {"code": code, "message": message})


def _public(doc: dict) -> dict:
    doc = dict(doc)
    doc["_id"] = str(doc["_id"])
    doc["artifact_id"] = str(doc["artifact_id"])
    doc["connector_id"] = str(doc["connector_id"])
    return doc


@router.post("/sessions/{session_id}/action-proposals")
def create_action_proposal(session_id: str, body: dict = Body(...), user=Depends(current_user), db=Depends(db_dep)):
    try:
        doc = action_proposals.generate_action_proposal(
            db, str(user["_id"]), body.get("connector_id", ""), session_id,
            body.get("artifact_version"), body.get("action_item_index"),
            body.get("project_key", ""), body.get("issue_type", ""),
            priority=body.get("priority"), labels=body.get("labels"))
    except action_proposals.ActionProposalNotFound:
        _err(404, "not_found", "Session or connector not found.")
    except action_proposals.MissingJiraConfiguration as e:
        _err(422, "missing_jira_configuration", str(e))
    except action_proposals.ActionItemNotFound as e:
        _err(404, "action_item_not_found", str(e))
    except action_proposals.ActionItemNotEligible as e:
        _err(422, "action_item_not_eligible", str(e))
    except action_proposals.MissingRequiredField as e:
        _err(422, "missing_required_field", str(e))
    return _public(doc)


@router.get("/action-proposals/{proposal_id}")
def get_action_proposal(proposal_id: str, user=Depends(current_user), db=Depends(db_dep)):
    try:
        doc = action_proposals.get_action_proposal_for_caller(db, str(user["_id"]), proposal_id)
    except action_proposals.ActionProposalNotFound:
        _err(404, "not_found", "Proposal not found.")
    return _public(doc)
