"""Sessions, transcripts and share links. The relay (via /internal) creates the session record when the owner starts
speaking and mirrors final utterances into `transcript_events`; this router only reads/administers them."""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import account_deletion, calendar_events, usage
from ..config import get_settings
from ..deps import current_user, db_dep, now, verified_user

router = APIRouter(prefix="/v1", tags=["sessions"])


def _err(status, code, message):
    raise HTTPException(status, {"code": code, "message": message})


def _owned(db, uid, session_id):
    s = db.sessions.find_one({"session_id": session_id, "owner_id": uid})
    if not s:
        _err(404, "not_found", "Session not found.")
    return s


# A session whose relay vanished (crash, kill, restart) never sends its closing report, so `ended_at` would stay empty
# forever. Once no usage report has arrived for this long it is settled as ended at its last sign of life. The window is
# longer than the usage reservation's own staleness so a brief API or network hiccup never ends a live session. A paused
# recording sends no audio, but the relay keeps sending a liveness report every ~30 s while its connection is open, so only
# a session with no relay behind it (crash, kill, restart) ever goes this quiet. Should a very old relay without the
# heartbeat go quiet anyway, its next report reopens the session (see internal.report).
ORPHAN_AFTER = usage.SESSION_STALE + 30


def _settle(db, s, usage_row=None):
    """Return the session row with `ended_at` filled in if it is an orphan. Idempotent: the update only applies while
    `ended_at` is still empty, so it never overwrites a real end."""
    if s.get("ended_at") is not None:
        return s
    if usage_row is None:
        usage_row = db.usage_sessions.find_one({"session_id": s["session_id"]}, {"last_report_at": 1})
    seen = [t for t in ((usage_row or {}).get("last_report_at"), s.get("started_at")) if t]
    if not seen:
        return s
    last = max(seen)
    if now() - last <= ORPHAN_AFTER:
        return s
    db.sessions.update_one({"_id": s["_id"], "ended_at": None}, {"$set": {"ended_at": last}})
    fresh = db.sessions.find_one({"_id": s["_id"]})
    return fresh or s


def _item(s, events=None):
    out = {"session_id": s["session_id"], "title": s.get("title") or "Untitled session", "started_at": s.get("started_at"),
           "ended_at": s.get("ended_at"), "sharing": bool(s.get("share_token")),
           "share_url": f"{get_settings().app_base_url.rstrip('/')}/s/{s['share_token']}" if s.get("share_token") else None}
    if events is not None:
        out["transcript"] = events
    return out


@router.get("/sessions")
def list_sessions(limit: int = Query(50, ge=1, le=200), user=Depends(current_user), db=Depends(db_dep)):
    rows = list(db.sessions.find({"owner_id": str(user["_id"])}).sort("started_at", -1).limit(limit))
    open_ids = [s["session_id"] for s in rows if s.get("ended_at") is None]
    usage_rows = {u["session_id"]: u for u in db.usage_sessions.find({"session_id": {"$in": open_ids}}, {"session_id": 1, "last_report_at": 1})} if open_ids else {}
    return {"sessions": [_item(_settle(db, s, usage_rows.get(s["session_id"]) or {})) for s in rows]}


@router.get("/sessions/{session_id}")
def get_session(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    s = _settle(db, _owned(db, str(user["_id"]), session_id))
    ev = [e["text"] for e in db.transcript_events.find({"session_id": session_id}).sort("seq", 1)]
    return _item(s, ev)


class TitleIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)


@router.patch("/sessions/{session_id}")
def rename_session(session_id: str, body: TitleIn, user=Depends(current_user), db=Depends(db_dep)):
    s = _owned(db, str(user["_id"]), session_id)
    db.sessions.update_one({"_id": s["_id"]}, {"$set": {"title": body.title.strip()}})
    return _item(db.sessions.find_one({"_id": s["_id"]}))


MAX_LINES = 10_000
MAX_LINE_CHARS = 4_000
MAX_TOTAL_CHARS = 600_000


class TranscriptIn(BaseModel):
    lines: list[str] = Field(max_length=MAX_LINES)


@router.put("/sessions/{session_id}/transcript")
def edit_transcript(session_id: str, body: TranscriptIn, user=Depends(current_user), db=Depends(db_dep)):
    """Owner edits the saved text of a finished session. The client sends the whole edited transcript; lines are matched
    to the stored utterances by position, so a line that was blanked out is removed. Only touches changed rows, never
    the share state. A late relay refinement matches on the original text, so it cannot overwrite an edit."""
    s = _settle(db, _owned(db, str(user["_id"]), session_id))
    if s.get("ended_at") is None:
        _err(409, "session_live", "This session is still recording. Stop it before editing the transcript.")
    lines = [ln.strip() for ln in body.lines]
    if any(len(ln) > MAX_LINE_CHARS for ln in lines) or sum(len(ln) for ln in lines) > MAX_TOTAL_CHARS:
        _err(422, "transcript_too_large", "That transcript is too long to save.")
    lines = [ln for ln in lines if ln]   # a blanked-out line means remove it
    if not lines:
        _err(422, "empty_transcript", "A transcript cannot be empty. Delete the transcript instead.")
    events = list(db.transcript_events.find({"session_id": session_id}).sort("seq", 1))
    for ev, text in zip(events, lines):
        if ev["text"] != text:
            db.transcript_events.update_one({"_id": ev["_id"]}, {"$set": {"text": text}})
    for ev in events[len(lines):]:
        db.transcript_events.delete_one({"_id": ev["_id"]})
    next_seq = (events[-1]["seq"] + 1) if events else 0
    for i, text in enumerate(lines[len(events):]):
        db.transcript_events.insert_one({"session_id": session_id, "seq": next_seq + i, "text": text, "created_at": now()})
    saved = [e["text"] for e in db.transcript_events.find({"session_id": session_id}).sort("seq", 1)]
    return _item(s, saved)


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    s = _owned(db, str(user["_id"]), session_id)
    db.transcript_events.delete_many({"session_id": session_id})
    db.artifacts.delete_many({"session_id": session_id})   # Phase 2 generated/corrected content for this session
    db.qa_turns.delete_many({"session_id": session_id})    # Phase 2 M7 Ask This Meeting history for this session
    db.feedback.delete_many({"session_id": session_id})    # Phase 2 M9 feedback on this session's artifacts/turns
    calendar_events.delete_references_for_session(db, session_id)  # P3.3 Workstream B: SS10's own deletion rule
    db.sessions.delete_one({"_id": s["_id"]})  # usage records are kept: they are billing history, not transcript content


@router.post("/sessions/{session_id}/share")
def enable_share(session_id: str, user=Depends(verified_user), db=Depends(db_dep)):
    s = _owned(db, str(user["_id"]), session_id)
    token = s.get("share_token") or secrets.token_urlsafe(16)
    db.sessions.update_one({"_id": s["_id"]}, {"$set": {"share_token": token, "shared_at": now()}})
    return _item(db.sessions.find_one({"_id": s["_id"]}))


@router.delete("/sessions/{session_id}/share")
def disable_share(session_id: str, user=Depends(current_user), db=Depends(db_dep)):
    s = _owned(db, str(user["_id"]), session_id)
    db.sessions.update_one({"_id": s["_id"]}, {"$unset": {"share_token": ""}})
    return _item(db.sessions.find_one({"_id": s["_id"]}))


@router.get("/shared/{token}")
def shared(token: str, db=Depends(db_dep)):
    """Public (no sign-in): viewers never consume minutes and need no account."""
    s = db.sessions.find_one({"share_token": token})
    if not s or account_deletion.is_deleting_uid(db, s.get("owner_id")):   # a tombstoned owner's links go dark immediately
        _err(404, "not_found", "This link is no longer active.")
    s = _settle(db, s)
    cfg = get_settings()
    ev = [e["text"] for e in db.transcript_events.find({"session_id": s["session_id"]}).sort("seq", 1)]
    return {"session_id": s["session_id"], "title": s.get("title") or "Untitled session", "live": s.get("ended_at") is None,
            "started_at": s.get("started_at"), "ended_at": s.get("ended_at"), "transcript": ev,
            "app_links": {"deep_link": f"scriptliv://s/{token}", "android_store": cfg.android_store_url or None,
                          "ios_store": cfg.ios_store_url or None}}
