"""Speech-relay-only endpoints. Authenticated with a shared secret header; never exposed to browsers/apps."""
import hashlib
import secrets

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import account_deletion, usage
from ..deps import db_dep, now, relay_auth
from ..security import decode_token

router = APIRouter(prefix="/internal/v1", tags=["internal"], dependencies=[Depends(relay_auth)])


class StartIn(BaseModel):
    token: str
    session_id: str = Field(min_length=6, max_length=64)


@router.post("/sessions/start")
def start(body: StartIn, db=Depends(db_dep)):
    """Called when a speaker connects: validates the customer token, checks quota, registers ownership."""
    claims = decode_token(body.token)
    user = None
    if claims:
        try:
            user = db.users.find_one({"_id": ObjectId(claims["sub"])})
        except Exception:
            user = None
    # a tombstoned account is refused like an unknown one: no session may start, or reconnect, once deletion has begun
    if not user or user.get("disabled") or user.get("deleting") or user.get("pwv", 0) != claims.get("pwv"):
        return {"allowed": False, "reason": "invalid_token", "remaining_seconds": 0}
    uid = str(user["_id"])
    if not user.get("email_verified"):
        return {"allowed": False, "reason": "email_not_verified", "remaining_seconds": 0, "user_id": uid}
    existing = db.sessions.find_one({"session_id": body.session_id})
    if existing and existing.get("owner_id") not in (None, uid):
        return {"allowed": False, "reason": "session_taken", "remaining_seconds": 0}
    auth = usage.authorize(db, uid, session_id=body.session_id)
    generation = None
    if auth["allowed"]:
        # every admitted speaker connection gets its own generation. The relay echoes it on each usage report, so a report
        # from a connection that has since been superseded can be recognized and kept away from the newer one's state.
        generation = secrets.token_hex(8)
        db.sessions.update_one({"session_id": body.session_id},
                               {"$set": {"owner_id": uid, "started_at": now(), "ended_at": None, "generation": generation},
                                "$setOnInsert": {"title": None, "created_at": now()}}, upsert=True)
    if account_deletion.reconcile_after_write(db, uid):
        # the tombstone landed while this request was running: whatever it wrote (session row, reservation) is swept
        return {"allowed": False, "reason": "invalid_token", "remaining_seconds": 0}
    return {**auth, "user_id": uid, **({"generation": generation} if generation else {})}


class ViewableIn(BaseModel):
    session_id: str = Field(min_length=6, max_length=64)


@router.post("/sessions/viewable")
def viewable(body: ViewableIn, db=Depends(db_dep)):
    """Viewer gate for the relay: may a viewer who knows this session id watch it right now?

    Yes only while the session row exists (deleting a transcript removes it), the owner currently has a share link on it
    (revoking the link unsets the token), and the owner's account is not being deleted or gone. The relay asks on every viewer
    connect and again while viewers stay connected, so revoking a share or deleting a session takes effect there too.

    `generation` identifies the current share: a digest of the share token, which is unset on revoke and new on every re-share.
    The relay remembers the generation each viewer was admitted under and drops a viewer whose generation is no longer current,
    so a viewer admitted before a revoke is not let back in by a later re-share. The token itself never leaves the API.
    A database error raises (HTTP 500), which the relay treats as "unknown", never as an allow."""
    s = db.sessions.find_one({"session_id": body.session_id}, {"owner_id": 1, "share_token": 1})
    ok = bool(s and s.get("share_token") and s.get("owner_id") and not account_deletion.account_unavailable(db, s["owner_id"]))
    return {"viewable": ok, "generation": hashlib.sha256(s["share_token"].encode()).hexdigest()[:16] if ok else None}


class UsageIn(BaseModel):
    user_id: str
    session_id: str
    cumulative_seconds: float = Field(ge=0, le=7 * 24 * 3600)
    final: bool = False
    generation: str | None = Field(default=None, max_length=64)   # from /sessions/start; absent on relays that predate fencing


@router.post("/usage")
def report(body: UsageIn, db=Depends(db_dep)):
    if account_deletion.account_unavailable(db, body.user_id):
        # Tombstoned or deleted: record nothing and tell the relay to stop the session (a non-final denial ends it; for the
        # final report a 200 stops its retries). The relay learns this within one report interval.
        return {"applied": {"applied_seconds": 0.0, "included": 0.0, "addon": 0.0, "unbilled_overshoot": 0.0},
                "allowed": False, "reason": "account_unavailable", "remaining_seconds": 0}
    # A report from a superseded connection is stale: its audio is still billed (the seconds were really spoken, and the count
    # is cumulative) but it must not end, reopen or extend anything for the connection that replaced it. A report without a
    # generation (an older relay) or for a row without one is treated as current, so a rolling deploy keeps working.
    row = db.sessions.find_one({"session_id": body.session_id, "owner_id": body.user_id}, {"generation": 1})
    stale = bool(body.generation and row and row.get("generation") and row["generation"] != body.generation)
    try:
        applied = usage.record(db, body.user_id, body.session_id, body.cumulative_seconds, final=body.final, close=not stale and body.final)
    except usage.SessionOwnerMismatch:
        raise HTTPException(409, {"code": "session_owner_mismatch", "message": "Session belongs to another account."})
    if stale:
        auth = usage.authorize(db, body.user_id) if body.final else {"allowed": False, "reason": "superseded", "remaining_seconds": 0}
        if account_deletion.reconcile_after_write(db, body.user_id):
            return {"applied": {"applied_seconds": 0.0, "included": 0.0, "addon": 0.0, "unbilled_overshoot": 0.0},
                    "allowed": False, "reason": "account_unavailable", "remaining_seconds": 0}
        return {"applied": applied, **auth, "stale": True}
    if body.final:
        auth = usage.authorize(db, body.user_id)  # session is over: plain account answer, no reservation to extend
    else:
        # extends the live session's grant; a late report for a session that already ended reopens nothing
        auth = usage.authorize(db, body.user_id, session_id=body.session_id, midsession=True)
    if body.final:
        # first closing report wins: a retried or duplicated one never moves the end time
        db.sessions.update_one({"session_id": body.session_id, "owner_id": body.user_id, "ended_at": None}, {"$set": {"ended_at": now()}})
    elif auth.get("allowed"):
        # a live report proves the relay is still serving this session: undo an end that was only inferred from silence
        db.sessions.update_one({"session_id": body.session_id, "owner_id": body.user_id, "ended_at": {"$ne": None}}, {"$set": {"ended_at": None}})
    if account_deletion.reconcile_after_write(db, body.user_id):   # tombstone landed mid-request: sweep what it wrote
        return {"applied": {"applied_seconds": 0.0, "included": 0.0, "addon": 0.0, "unbilled_overshoot": 0.0},
                "allowed": False, "reason": "account_unavailable", "remaining_seconds": 0}
    return {"applied": applied, **auth}
