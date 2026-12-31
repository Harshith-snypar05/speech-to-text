"""P3.3 Workstream C (OWNER AUTHORIZED 2026-12-29) -- the one HTTP route for the meeting-preparation read
view. Read-only; calls no external provider; creates no ActionProposal; reuses `current_user` exactly like
every other authenticated route -- no new authorization primitive."""
from fastapi import APIRouter, Depends, HTTPException

from .. import meeting_preparation
from ..deps import current_user, db_dep

router = APIRouter(prefix="/v1", tags=["meeting-preparation"])


def _err(status, code, message):
    raise HTTPException(status, {"code": code, "message": message})


@router.get("/sessions/{session_id}/preparation")
def get_meeting_preparation(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    try:
        return meeting_preparation.prepare_meeting(db, str(user["_id"]), session_id)
    except meeting_preparation.MeetingPreparationNotFound:
        _err(404, "not_found", "Session not found.")
