"""Meeting-intelligence artifacts: generate/retrieve/correct/regenerate an Executive Summary (Phase 2,
Milestone 1), Structured Meeting Notes (Phase 2, Milestone 2), a Decision Register (Phase 2, Milestone 3),
Action Items (Milestone 4), Risks and Blockers (Milestone 5), and Open Questions and Dependencies
(Milestone 6), plus each one's version history -- and Ask This Meeting (Milestone 7), an append-only Q&A log
with no version/correction concept of its own (see intelligence.py). Reuses the ownership check and the
session-live gate already enforced by routers/sessions.py, so access control and the "must be ended first"
rule stay in exactly one place."""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import intelligence
from ..deps import current_user, db_dep
from .sessions import _owned, _settle

router = APIRouter(prefix="/v1", tags=["intelligence"])

MAX_CLAIM_CHARS = 4_000   # matches sessions.py's MAX_LINE_CHARS convention for user-editable text


def _err(status, code, message):
    raise HTTPException(status, {"code": code, "message": message})


def _ended_owned_session(db, uid, session_id):
    s = _settle(db, _owned(db, uid, session_id))
    if s.get("ended_at") is None:
        _err(409, "session_live", "This session is still recording. Stop it before generating a summary.")
    return s


@router.post("/sessions/{session_id}/summary")
def generate_summary(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.start_generation(db, str(user["_id"]), session_id)
    except intelligence.ArtifactExists:
        _err(409, "artifact_exists", "A summary already exists for this session. Use regenerate instead.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/summary")
def get_summary(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "executive_summary")
    if doc is None:
        _err(404, "not_found", "No summary has been generated for this session yet.")
    return intelligence.to_response(doc)


class ClaimIn(BaseModel):
    text: str = Field(max_length=MAX_CLAIM_CHARS)
    evidence_seqs: list[int] = Field(default_factory=list, max_length=200)


class SummaryContentIn(BaseModel):
    purpose: ClaimIn
    outcome: ClaimIn
    key_points: list[ClaimIn] = Field(default_factory=list, max_length=50)
    conclusions: list[ClaimIn] = Field(default_factory=list, max_length=50)
    uncertainties: list[str] = Field(default_factory=list, max_length=50)


class CorrectionIn(BaseModel):
    version: int = Field(ge=1)   # explicit target -- never "whichever version happens to be current"
    content: SummaryContentIn


@router.put("/sessions/{session_id}/summary")
def correct_summary(session_id: str, body: CorrectionIn, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.correct(db, session_id, body.version, body.content.model_dump())
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", "No summary has been generated for this session yet.")
    except intelligence.VersionNotFound:
        _err(404, "version_not_found", "That summary version does not exist.")
    return intelligence.to_response(doc)


@router.post("/sessions/{session_id}/summary/regenerate")
def regenerate_summary(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.regenerate(db, session_id)
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", "No summary exists yet for this session. Generate one first.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/summary/versions")
def summary_versions(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "executive_summary")
    if doc is None:
        _err(404, "not_found", "No summary has been generated for this session yet.")
    return {"versions": intelligence.version_list(doc)}


@router.get("/sessions/{session_id}/summary/versions/compare")
def summary_version_compare(session_id: str, a: int = Query(ge=1), b: int = Query(ge=1), user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "executive_summary")
    if doc is None:
        _err(404, "not_found", "No summary has been generated for this session yet.")
    result = intelligence.version_compare(doc, a, b)
    if result is None:
        _err(404, "version_not_found", "One or both summary versions do not exist.")
    return result


@router.get("/sessions/{session_id}/summary/versions/{version}")
def summary_version_detail(session_id: str, version: int, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "executive_summary")
    if doc is None:
        _err(404, "not_found", "No summary has been generated for this session yet.")
    detail = intelligence.version_detail(doc, version)
    if detail is None:
        _err(404, "version_not_found", "That summary version does not exist.")
    return detail


# --- Structured Meeting Notes (Phase 2, Milestone 2) ----------------------------------------------------------
# Same generate/retrieve/correct/regenerate/versions shape as the Executive Summary above, on the
# "structured_notes" artifact type. Kept as its own set of routes (not a generic /artifacts/{type} route) so
# each capability's URL stays simple and its request/response shapes stay independently typed.

class NoteItemIn(BaseModel):
    kind: str = Field(pattern="^(fact|proposal|decision|unresolved)$")
    text: str = Field(max_length=MAX_CLAIM_CHARS)
    evidence_seqs: list[int] = Field(default_factory=list, max_length=200)


class TopicIn(BaseModel):
    topic: str = Field(max_length=200)
    items: list[NoteItemIn] = Field(default_factory=list, max_length=30)


class NotesContentIn(BaseModel):
    topics: list[TopicIn] = Field(default_factory=list, max_length=20)
    uncertainties: list[str] = Field(default_factory=list, max_length=50)


class NotesCorrectionIn(BaseModel):
    version: int = Field(ge=1)   # explicit target -- never "whichever version happens to be current"
    content: NotesContentIn


@router.post("/sessions/{session_id}/notes")
def generate_notes(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.start_generation(db, str(user["_id"]), session_id, type_="structured_notes")
    except intelligence.ArtifactExists:
        _err(409, "artifact_exists", "Notes already exist for this session. Use regenerate instead.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/notes")
def get_notes(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "structured_notes")
    if doc is None:
        _err(404, "not_found", "No notes have been generated for this session yet.")
    return intelligence.to_response(doc)


@router.put("/sessions/{session_id}/notes")
def correct_notes(session_id: str, body: NotesCorrectionIn, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.correct(db, session_id, body.version, body.content.model_dump(), type_="structured_notes")
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", "No notes have been generated for this session yet.")
    except intelligence.VersionNotFound:
        _err(404, "version_not_found", "That notes version does not exist.")
    return intelligence.to_response(doc)


@router.post("/sessions/{session_id}/notes/regenerate")
def regenerate_notes(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.regenerate(db, session_id, type_="structured_notes")
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", "No notes exist yet for this session. Generate them first.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/notes/versions")
def notes_versions(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "structured_notes")
    if doc is None:
        _err(404, "not_found", "No notes have been generated for this session yet.")
    return {"versions": intelligence.version_list(doc)}


@router.get("/sessions/{session_id}/notes/versions/compare")
def notes_version_compare(session_id: str, a: int = Query(ge=1), b: int = Query(ge=1), user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "structured_notes")
    if doc is None:
        _err(404, "not_found", "No notes have been generated for this session yet.")
    result = intelligence.version_compare(doc, a, b)
    if result is None:
        _err(404, "version_not_found", "One or both notes versions do not exist.")
    return result


@router.get("/sessions/{session_id}/notes/versions/{version}")
def notes_version_detail(session_id: str, version: int, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "structured_notes")
    if doc is None:
        _err(404, "not_found", "No notes have been generated for this session yet.")
    detail = intelligence.version_detail(doc, version)
    if detail is None:
        _err(404, "version_not_found", "That notes version does not exist.")
    return detail


# --- Decision Register (Phase 2, Milestone 3) -------------------------------------------------------------------
# Same generate/retrieve/correct/regenerate/versions shape as Summary/Notes above, on the "decision_register"
# artifact type.

class DecisionItemIn(BaseModel):
    text: str = Field(max_length=MAX_CLAIM_CHARS)
    rationale: str = Field(default="", max_length=MAX_CLAIM_CHARS)
    owner: str | None = Field(default=None, max_length=200)
    date: str | None = Field(default=None, max_length=50)
    evidence_seqs: list[int] = Field(default_factory=list, max_length=200)


class DecisionRegisterContentIn(BaseModel):
    decisions: list[DecisionItemIn] = Field(default_factory=list, max_length=30)
    uncertainties: list[str] = Field(default_factory=list, max_length=50)


class DecisionsCorrectionIn(BaseModel):
    version: int = Field(ge=1)   # explicit target -- never "whichever version happens to be current"
    content: DecisionRegisterContentIn


@router.post("/sessions/{session_id}/decisions")
def generate_decisions(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.start_generation(db, str(user["_id"]), session_id, type_="decision_register")
    except intelligence.ArtifactExists:
        _err(409, "artifact_exists", "A decision register already exists for this session. Use regenerate instead.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/decisions")
def get_decisions(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "decision_register")
    if doc is None:
        _err(404, "not_found", "No decision register has been generated for this session yet.")
    return intelligence.to_response(doc)


@router.put("/sessions/{session_id}/decisions")
def correct_decisions(session_id: str, body: DecisionsCorrectionIn, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.correct(db, session_id, body.version, body.content.model_dump(), type_="decision_register")
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", "No decision register has been generated for this session yet.")
    except intelligence.VersionNotFound:
        _err(404, "version_not_found", "That decision register version does not exist.")
    return intelligence.to_response(doc)


@router.post("/sessions/{session_id}/decisions/regenerate")
def regenerate_decisions(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.regenerate(db, session_id, type_="decision_register")
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", "No decision register exists yet for this session. Generate one first.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/decisions/versions")
def decisions_versions(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "decision_register")
    if doc is None:
        _err(404, "not_found", "No decision register has been generated for this session yet.")
    return {"versions": intelligence.version_list(doc)}


@router.get("/sessions/{session_id}/decisions/versions/compare")
def decisions_version_compare(session_id: str, a: int = Query(ge=1), b: int = Query(ge=1), user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "decision_register")
    if doc is None:
        _err(404, "not_found", "No decision register has been generated for this session yet.")
    result = intelligence.version_compare(doc, a, b)
    if result is None:
        _err(404, "version_not_found", "One or both decision register versions do not exist.")
    return result


@router.get("/sessions/{session_id}/decisions/versions/{version}")
def decisions_version_detail(session_id: str, version: int, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "decision_register")
    if doc is None:
        _err(404, "not_found", "No decision register has been generated for this session yet.")
    detail = intelligence.version_detail(doc, version)
    if detail is None:
        _err(404, "version_not_found", "That decision register version does not exist.")
    return detail


# --- Action Items (Phase 2, Milestone 4) --------------------------------------------------------------------
# Same generate/retrieve/correct/regenerate/versions shape as Summary/Notes/Decisions above, on the
# "action_items" artifact type.

class ActionItemIn(BaseModel):
    task: str = Field(max_length=MAX_CLAIM_CHARS)
    owner: str | None = Field(default=None, max_length=200)
    due_date: str | None = Field(default=None, max_length=50)
    status: str = Field(default="open", pattern="^(open|done|cancelled)$")
    evidence_seqs: list[int] = Field(default_factory=list, max_length=200)


class ActionItemsContentIn(BaseModel):
    action_items: list[ActionItemIn] = Field(default_factory=list, max_length=30)
    uncertainties: list[str] = Field(default_factory=list, max_length=50)


class ActionItemsCorrectionIn(BaseModel):
    version: int = Field(ge=1)   # explicit target -- never "whichever version happens to be current"
    content: ActionItemsContentIn


@router.post("/sessions/{session_id}/action-items")
def generate_action_items(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.start_generation(db, str(user["_id"]), session_id, type_="action_items")
    except intelligence.ArtifactExists:
        _err(409, "artifact_exists", "Action items already exist for this session. Use regenerate instead.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/action-items")
def get_action_items(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "action_items")
    if doc is None:
        _err(404, "not_found", "No action items have been generated for this session yet.")
    return intelligence.to_response(doc)


@router.put("/sessions/{session_id}/action-items")
def correct_action_items(session_id: str, body: ActionItemsCorrectionIn, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.correct(db, session_id, body.version, body.content.model_dump(), type_="action_items")
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", "No action items have been generated for this session yet.")
    except intelligence.VersionNotFound:
        _err(404, "version_not_found", "That action items version does not exist.")
    return intelligence.to_response(doc)


@router.post("/sessions/{session_id}/action-items/regenerate")
def regenerate_action_items(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.regenerate(db, session_id, type_="action_items")
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", "No action items exist yet for this session. Generate them first.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/action-items/versions")
def action_items_versions(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "action_items")
    if doc is None:
        _err(404, "not_found", "No action items have been generated for this session yet.")
    return {"versions": intelligence.version_list(doc)}


@router.get("/sessions/{session_id}/action-items/versions/compare")
def action_items_version_compare(session_id: str, a: int = Query(ge=1), b: int = Query(ge=1), user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "action_items")
    if doc is None:
        _err(404, "not_found", "No action items have been generated for this session yet.")
    result = intelligence.version_compare(doc, a, b)
    if result is None:
        _err(404, "version_not_found", "One or both action items versions do not exist.")
    return result


@router.get("/sessions/{session_id}/action-items/versions/{version}")
def action_items_version_detail(session_id: str, version: int, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "action_items")
    if doc is None:
        _err(404, "not_found", "No action items have been generated for this session yet.")
    detail = intelligence.version_detail(doc, version)
    if detail is None:
        _err(404, "version_not_found", "That action items version does not exist.")
    return detail


# --- Risks and Blockers (Phase 2, Milestone 5) ----------------------------------------------------------------
# Same generate/retrieve/correct/regenerate/versions shape as Summary/Notes/Decisions/Action Items above, on
# the "risks_blockers" artifact type.

class RiskItemIn(BaseModel):
    issue: str = Field(max_length=MAX_CLAIM_CHARS)
    kind: str = Field(default="risk", pattern="^(risk|blocker)$")
    impact: str = Field(default="", max_length=MAX_CLAIM_CHARS)
    mitigation: str = Field(default="", max_length=MAX_CLAIM_CHARS)
    owner: str | None = Field(default=None, max_length=200)
    status: str = Field(default="open", pattern="^(open|resolved)$")
    evidence_seqs: list[int] = Field(default_factory=list, max_length=200)


class RisksContentIn(BaseModel):
    risks: list[RiskItemIn] = Field(default_factory=list, max_length=30)
    uncertainties: list[str] = Field(default_factory=list, max_length=50)


class RisksCorrectionIn(BaseModel):
    version: int = Field(ge=1)   # explicit target -- never "whichever version happens to be current"
    content: RisksContentIn


@router.post("/sessions/{session_id}/risks")
def generate_risks(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.start_generation(db, str(user["_id"]), session_id, type_="risks_blockers")
    except intelligence.ArtifactExists:
        _err(409, "artifact_exists", "Risks and blockers already exist for this session. Use regenerate instead.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/risks")
def get_risks(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "risks_blockers")
    if doc is None:
        _err(404, "not_found", "No risks/blockers have been generated for this session yet.")
    return intelligence.to_response(doc)


@router.put("/sessions/{session_id}/risks")
def correct_risks(session_id: str, body: RisksCorrectionIn, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.correct(db, session_id, body.version, body.content.model_dump(), type_="risks_blockers")
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", "No risks/blockers have been generated for this session yet.")
    except intelligence.VersionNotFound:
        _err(404, "version_not_found", "That risks/blockers version does not exist.")
    return intelligence.to_response(doc)


@router.post("/sessions/{session_id}/risks/regenerate")
def regenerate_risks(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.regenerate(db, session_id, type_="risks_blockers")
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", "No risks/blockers exist yet for this session. Generate them first.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/risks/versions")
def risks_versions(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "risks_blockers")
    if doc is None:
        _err(404, "not_found", "No risks/blockers have been generated for this session yet.")
    return {"versions": intelligence.version_list(doc)}


@router.get("/sessions/{session_id}/risks/versions/compare")
def risks_version_compare(session_id: str, a: int = Query(ge=1), b: int = Query(ge=1), user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "risks_blockers")
    if doc is None:
        _err(404, "not_found", "No risks/blockers have been generated for this session yet.")
    result = intelligence.version_compare(doc, a, b)
    if result is None:
        _err(404, "version_not_found", "One or both risks/blockers versions do not exist.")
    return result


@router.get("/sessions/{session_id}/risks/versions/{version}")
def risks_version_detail(session_id: str, version: int, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "risks_blockers")
    if doc is None:
        _err(404, "not_found", "No risks/blockers have been generated for this session yet.")
    detail = intelligence.version_detail(doc, version)
    if detail is None:
        _err(404, "version_not_found", "That risks/blockers version does not exist.")
    return detail


# --- Open Questions and Dependencies (Phase 2, Milestone 6) ------------------------------------------------
# Same generate/retrieve/correct/regenerate/versions shape as Summary/Notes/Decisions/Action Items/Risks
# above, on the "open_questions" artifact type.

class OpenQuestionItemIn(BaseModel):
    question: str = Field(max_length=MAX_CLAIM_CHARS)
    kind: str = Field(default="question", pattern="^(question|dependency)$")
    context: str = Field(default="", max_length=MAX_CLAIM_CHARS)
    related_to: str = Field(default="", max_length=MAX_CLAIM_CHARS)
    responsible: str | None = Field(default=None, max_length=200)
    follow_up: str = Field(default="", max_length=MAX_CLAIM_CHARS)
    resolution_status: str = Field(default="open", pattern="^(open|resolved)$")
    answer: str = Field(default="", max_length=MAX_CLAIM_CHARS)
    evidence_seqs: list[int] = Field(default_factory=list, max_length=200)


class OpenQuestionsContentIn(BaseModel):
    open_questions: list[OpenQuestionItemIn] = Field(default_factory=list, max_length=30)
    uncertainties: list[str] = Field(default_factory=list, max_length=50)


class OpenQuestionsCorrectionIn(BaseModel):
    version: int = Field(ge=1)   # explicit target -- never "whichever version happens to be current"
    content: OpenQuestionsContentIn


@router.post("/sessions/{session_id}/open-questions")
def generate_open_questions(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.start_generation(db, str(user["_id"]), session_id, type_="open_questions")
    except intelligence.ArtifactExists:
        _err(409, "artifact_exists", "Open questions already exist for this session. Use regenerate instead.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/open-questions")
def get_open_questions(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "open_questions")
    if doc is None:
        _err(404, "not_found", "No open questions have been generated for this session yet.")
    return intelligence.to_response(doc)


@router.put("/sessions/{session_id}/open-questions")
def correct_open_questions(session_id: str, body: OpenQuestionsCorrectionIn, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.correct(db, session_id, body.version, body.content.model_dump(), type_="open_questions")
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", "No open questions have been generated for this session yet.")
    except intelligence.VersionNotFound:
        _err(404, "version_not_found", "That open questions version does not exist.")
    return intelligence.to_response(doc)


@router.post("/sessions/{session_id}/open-questions/regenerate")
def regenerate_open_questions(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.regenerate(db, session_id, type_="open_questions")
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", "No open questions exist yet for this session. Generate them first.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/open-questions/versions")
def open_questions_versions(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "open_questions")
    if doc is None:
        _err(404, "not_found", "No open questions have been generated for this session yet.")
    return {"versions": intelligence.version_list(doc)}


@router.get("/sessions/{session_id}/open-questions/versions/compare")
def open_questions_version_compare(session_id: str, a: int = Query(ge=1), b: int = Query(ge=1), user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "open_questions")
    if doc is None:
        _err(404, "not_found", "No open questions have been generated for this session yet.")
    result = intelligence.version_compare(doc, a, b)
    if result is None:
        _err(404, "version_not_found", "One or both open questions versions do not exist.")
    return result


@router.get("/sessions/{session_id}/open-questions/versions/{version}")
def open_questions_version_detail(session_id: str, version: int, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, "open_questions")
    if doc is None:
        _err(404, "not_found", "No open questions have been generated for this session yet.")
    detail = intelligence.version_detail(doc, version)
    if detail is None:
        _err(404, "version_not_found", "That open questions version does not exist.")
    return detail


# --- Ask This Meeting (Phase 2, Milestone 7) --------------------------------------------------------------------
# Not a versioned artifact (see intelligence.py's module docstring on `qa_turns`) -- no correct/regenerate here,
# just "ask a new question" (append-only) and "list the questions already asked". Same ownership/session-ended
# gating as every generate-style endpoint above, reusing _ended_owned_session and _owned unchanged.

class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_CLAIM_CHARS)


@router.post("/sessions/{session_id}/ask")
def ask_question(session_id: str, body: AskIn, user=Depends(current_user), db=Depends(db_dep)):
    _ended_owned_session(db, str(user["_id"]), session_id)
    return intelligence.ask_question(db, str(user["_id"]), session_id, body.question.strip())


@router.get("/sessions/{session_id}/ask")
def ask_history(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    return {"turns": intelligence.qa_history(db, session_id)}


# --- Meeting Templates (Phase 2, Milestone 8) -------------------------------------------------------------------
# Six templates (sales call, interview, sprint planning, stand-up, customer discovery, project review), each
# its own versioned/correctable artifact under the composite type `f"meeting_template:{template_name}"` (see
# intelligence.py's `MEETING_TEMPLATES`/`_TYPE_CONFIG` wiring) -- same generate/get/correct/regenerate/versions
# shape as every milestone above, just parameterized by a `template_name` path segment instead of a fixed URL.
# `TemplateItemIn`/`TemplateContentIn` are generic across all six templates: every field's items use the same
# {text, owner, date, evidence_seqs} shape regardless of whether that field is a "claims" or "commitments" kind
# (owner/date simply stay null for a claims-kind field) -- the validator, not this input model, is what decides
# which fields are allowed to keep a non-null owner/date for a given template.

def _known_template(template_name: str) -> None:
    if template_name not in intelligence.MEETING_TEMPLATES:
        _err(400, "unknown_template",
             f"Unknown template {template_name!r}. Choose one of: {', '.join(sorted(intelligence.MEETING_TEMPLATES))}.")


class TemplateItemIn(BaseModel):
    text: str = Field(max_length=MAX_CLAIM_CHARS)
    owner: str | None = Field(default=None, max_length=200)
    date: str | None = Field(default=None, max_length=50)
    evidence_seqs: list[int] = Field(default_factory=list, max_length=200)


class TemplateContentIn(BaseModel):
    fields: dict[str, list[TemplateItemIn]] = Field(default_factory=dict)
    uncertainties: list[str] = Field(default_factory=list, max_length=50)


class TemplateCorrectionIn(BaseModel):
    version: int = Field(ge=1)   # explicit target -- never "whichever version happens to be current"
    content: TemplateContentIn


def _flatten_template_content(content: TemplateContentIn) -> dict:
    flat = {name: [item.model_dump() for item in items] for name, items in content.fields.items()}
    flat["uncertainties"] = content.uncertainties
    return flat


@router.get("/sessions/{session_id}/templates")
def list_templates(user=Depends(current_user)):
    return {"templates": sorted(intelligence.MEETING_TEMPLATES)}


@router.post("/sessions/{session_id}/templates/{template_name}")
def generate_template(session_id: str, template_name: str, user=Depends(current_user), db=Depends(db_dep)):
    _known_template(template_name)
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.start_generation(db, str(user["_id"]), session_id, type_=f"meeting_template:{template_name}")
    except intelligence.ArtifactExists:
        _err(409, "artifact_exists", f"A {template_name} template already exists for this session. Use regenerate instead.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/templates/{template_name}")
def get_template(session_id: str, template_name: str, user=Depends(current_user), db=Depends(db_dep)):
    _known_template(template_name)
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, f"meeting_template:{template_name}")
    if doc is None:
        _err(404, "not_found", f"No {template_name} template has been generated for this session yet.")
    return intelligence.to_response(doc)


@router.put("/sessions/{session_id}/templates/{template_name}")
def correct_template(session_id: str, template_name: str, body: TemplateCorrectionIn, user=Depends(current_user), db=Depends(db_dep)):
    _known_template(template_name)
    _owned(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.correct(db, session_id, body.version, _flatten_template_content(body.content),
                                    type_=f"meeting_template:{template_name}")
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", f"No {template_name} template has been generated for this session yet.")
    except intelligence.VersionNotFound:
        _err(404, "version_not_found", "That template version does not exist.")
    return intelligence.to_response(doc)


@router.post("/sessions/{session_id}/templates/{template_name}/regenerate")
def regenerate_template(session_id: str, template_name: str, user=Depends(current_user), db=Depends(db_dep)):
    _known_template(template_name)
    _ended_owned_session(db, str(user["_id"]), session_id)
    try:
        doc = intelligence.regenerate(db, session_id, type_=f"meeting_template:{template_name}")
    except intelligence.ArtifactNotFound:
        _err(404, "not_found", f"No {template_name} template exists yet for this session. Generate one first.")
    return intelligence.to_response(doc)


@router.get("/sessions/{session_id}/templates/{template_name}/versions")
def template_versions(session_id: str, template_name: str, user=Depends(current_user), db=Depends(db_dep)):
    _known_template(template_name)
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, f"meeting_template:{template_name}")
    if doc is None:
        _err(404, "not_found", f"No {template_name} template has been generated for this session yet.")
    return {"versions": intelligence.version_list(doc)}


@router.get("/sessions/{session_id}/templates/{template_name}/versions/compare")
def template_version_compare(session_id: str, template_name: str, a: int = Query(ge=1), b: int = Query(ge=1), user=Depends(current_user), db=Depends(db_dep)):
    _known_template(template_name)
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, f"meeting_template:{template_name}")
    if doc is None:
        _err(404, "not_found", f"No {template_name} template has been generated for this session yet.")
    result = intelligence.version_compare(doc, a, b)
    if result is None:
        _err(404, "version_not_found", "One or both template versions do not exist.")
    return result


@router.get("/sessions/{session_id}/templates/{template_name}/versions/{version}")
def template_version_detail(session_id: str, template_name: str, version: int, user=Depends(current_user), db=Depends(db_dep)):
    _known_template(template_name)
    _owned(db, str(user["_id"]), session_id)
    doc = intelligence.get_artifact(db, session_id, f"meeting_template:{template_name}")
    if doc is None:
        _err(404, "not_found", f"No {template_name} template has been generated for this session yet.")
    detail = intelligence.version_detail(doc, version)
    if detail is None:
        _err(404, "version_not_found", "That template version does not exist.")
    return detail


# --- Evaluation Feedback (Phase 2, Milestone 9) -----------------------------------------------------------------
# Not a versioned artifact (see intelligence.py's module section) -- flag a specific generated item (identified
# by `artifact_type` + `version`) or a Q&A turn (identified by `artifact_type="ask"` + `turn_id`) as
# incorrect/incomplete/unsupported/useful. Same ownership/session-scoping discipline as every other endpoint.

_KNOWN_ARTIFACT_TYPES = intelligence.ARTIFACT_TYPES | {"ask"} | {f"meeting_template:{t}" for t in intelligence.MEETING_TEMPLATES}


class FeedbackIn(BaseModel):
    artifact_type: str = Field(max_length=50)
    version: int | None = Field(default=None, ge=1)
    turn_id: str | None = Field(default=None, max_length=50)
    category: str = Field(pattern="^(incorrect|incomplete|unsupported|useful)$")
    quote: str = Field(default="", max_length=MAX_CLAIM_CHARS)
    note: str = Field(default="", max_length=MAX_CLAIM_CHARS)


@router.post("/sessions/{session_id}/feedback")
def submit_feedback(session_id: str, body: FeedbackIn, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    if body.artifact_type not in _KNOWN_ARTIFACT_TYPES:
        _err(400, "unknown_artifact_type", f"Unknown artifact_type {body.artifact_type!r}.")
    if body.artifact_type == "ask":
        if not body.turn_id:
            _err(422, "turn_id_required", "turn_id is required when artifact_type is 'ask'.")
    elif body.version is None:
        _err(422, "version_required", "version is required for a versioned artifact_type.")
    return intelligence.submit_feedback(db, str(user["_id"]), session_id, body.artifact_type, body.category,
                                          version=body.version, turn_id=body.turn_id, quote=body.quote, note=body.note)


@router.get("/sessions/{session_id}/feedback")
def list_feedback(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    return {"feedback": intelligence.list_feedback(db, session_id)}


@router.delete("/sessions/{session_id}/feedback/{feedback_id}", status_code=204)
def delete_feedback(session_id: str, feedback_id: str, user=Depends(current_user), db=Depends(db_dep)):
    _owned(db, str(user["_id"]), session_id)
    try:
        intelligence.delete_feedback(db, str(user["_id"]), session_id, feedback_id)
    except intelligence.FeedbackNotFound:
        _err(404, "not_found", "That feedback entry does not exist.")
