"""P3.3 Workstream B (OWNER AUTHORIZED 2026-12-29) -- links a Google Calendar event to zero-or-one
ScriptLiv session. Personal-by-default ownership, denormalized from the owning connector, but the
denormalized field is NEVER itself the authorization check -- every authorization decision funnels through
the one existing, single-source-of-truth function, `app.connectors.get_connector_for_caller`, never
re-implemented or bypassed here.

A reference survives connector revocation (SS7/SS10's own requirement) -- revocation only hard-deletes
`ConnectorCredential` rows (`app.credentials.delete_credentials_for_connector`), never touches this
collection. A reference is deleted when its linked session is deleted (`delete_references_for_session`,
called from `app/routers/sessions.py::delete_session` -- one new line added to that existing function, same
D2-style minimal-hook precedent P3.2.3's own `app/workspaces.py::remove_member` established).

Sessions pre-date P3.2 entirely and have no workspace concept -- `associate_calendar_event` therefore
requires BOTH admin-level connector authorization (the connector may be workspace-owned) AND personal
session ownership (`_session_owned_by`, a replicated `_owned`-equivalent check) independently; this is a
genuine architectural tension, resolved by requiring both checks rather than inventing a new, parallel
authorization scheme.

`find_candidate_events_for_session` is a pure, stateless matching function -- never auto-picks when
ambiguous, never uses title for matching (this project's standing rule: titles are never reliable identity
signals), excludes cancelled and all-day events from candidacy. It NEVER itself creates a reference; only
`associate_calendar_event` does that, and only for an explicit, already-resolved event."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from bson import ObjectId
from pymongo import ReturnDocument

from . import connectors as conn
from .google_calendar_adapter import CalendarEvent

COLLECTION = "calendar_event_references"


class CalendarEventReferenceNotFound(Exception):
    """Malformed id, nonexistent reference, or unauthorized caller -- all three indistinguishable, same
    discipline as every other *NotFound exception in this codebase."""


class AmbiguousEventMatch(Exception):
    """Raised by callers that choose to treat ambiguity as fatal -- `find_candidate_events_for_session`
    itself never raises this; it returns a `MatchResult` instead, leaving the decision to its caller."""

    def __init__(self, message: str, candidates: list[CalendarEvent]):
        super().__init__(message)
        self.candidates = candidates


def _session_owned_by(db, session_id: str, user_id: str) -> dict | None:
    """Same convention `app/routers/sessions.py::_owned` already uses -- replicated, not imported
    cross-module (sessions pre-date this module and have no shared private-helper surface)."""
    return db.sessions.find_one({"session_id": session_id, "owner_id": user_id})


def associate_calendar_event(db, caller_user_id: str, connector_id: str, session_id: str, event: CalendarEvent) -> dict:
    """The one entry point that creates or updates a reference. Idempotent and duplicate-proof via a single
    atomic `find_one_and_update(upsert=True)` keyed on `(connector_id, external_event_id)` -- never a
    check-then-insert. Refuses to CREATE a new reference to an event whose own `status` is already
    `"cancelled"` (there is nothing useful to prepare for), but a cancelled status on an UPDATE to an
    existing reference is allowed through -- the reference's cached fields are refreshed either way, the
    cancellation itself is the caller's own business, not this function's to block."""
    try:
        connector = conn.get_connector_for_caller(db, caller_user_id, connector_id, "admin")
    except conn.ConnectorNotFound:
        raise CalendarEventReferenceNotFound(f"connector_id={connector_id} not found or not authorized")
    session = _session_owned_by(db, session_id, caller_user_id)
    if session is None:
        raise CalendarEventReferenceNotFound(f"session_id={session_id} not found or not owned by caller")
    if event.status == "cancelled":
        existing = db[COLLECTION].find_one({"connector_id": connector["_id"], "external_event_id": event.external_event_id})
        if existing is None:
            raise CalendarEventReferenceNotFound(f"event {event.external_event_id!r} is cancelled; refusing to create a new reference to it")
    now = time.time()
    doc = db[COLLECTION].find_one_and_update(
        {"connector_id": connector["_id"], "external_event_id": event.external_event_id},
        {
            "$set": {
                "owner_canonical": connector["owner_canonical"],
                "title": event.title, "start": event.start, "end": event.end,
                "all_day": event.all_day, "time_zone": event.time_zone, "attendee_count": event.attendee_count,
                "session_id": session_id, "updated_at": now,
            },
            "$setOnInsert": {
                "_id": ObjectId(), "connector_id": connector["_id"],
                "external_event_id": event.external_event_id, "created_at": now,
            },
        },
        upsert=True, return_document=ReturnDocument.AFTER)
    return doc


@dataclass
class MatchResult:
    status: str   # "none" | "unambiguous" | "ambiguous"
    candidates: list[CalendarEvent] = field(default_factory=list)


def find_candidate_events_for_session(events: list[CalendarEvent], session_start_epoch: float, session_end_epoch: float,
                                       tolerance_seconds: float = 900) -> MatchResult:
    """Pure function, no database access. Excludes cancelled and all-day events from candidacy (an
    all-day event's own "time" carries no useful overlap signal; a cancelled event is not a real candidate
    meeting). Overlap test: `event_start <= window_end and event_end >= window_start`, where the session's
    own window is padded by `tolerance_seconds` on both sides (a meeting that started recording a few
    minutes late/early should still match its calendar event). NEVER uses title for matching -- this
    project's standing rule that titles are not a reliable identity signal applies here exactly as it does
    everywhere else."""
    import datetime

    window_start = session_start_epoch - tolerance_seconds
    window_end = session_end_epoch + tolerance_seconds
    candidates = []
    for event in events:
        if event.status == "cancelled" or event.all_day:
            continue
        try:
            event_start = datetime.datetime.fromisoformat(event.start).timestamp()
            event_end = datetime.datetime.fromisoformat(event.end).timestamp()
        except (ValueError, TypeError):
            continue
        if event_start <= window_end and event_end >= window_start:
            candidates.append(event)
    if not candidates:
        return MatchResult(status="none")
    if len(candidates) == 1:
        return MatchResult(status="unambiguous", candidates=candidates)
    return MatchResult(status="ambiguous", candidates=candidates)


def get_calendar_event_reference_for_caller(db, caller_user_id: str, reference_id: str) -> dict:
    """Mirrors `conn.get_connector_for_caller`'s own contract exactly -- authorization is re-derived from
    the reference's own `connector_id` every time, never assumed from merely knowing the reference id."""
    from bson.errors import InvalidId
    try:
        oid = ObjectId(reference_id)
    except (InvalidId, TypeError):
        raise CalendarEventReferenceNotFound(reference_id)
    reference = db[COLLECTION].find_one({"_id": oid})
    if reference is None:
        raise CalendarEventReferenceNotFound(reference_id)
    try:
        conn.get_connector_for_caller(db, caller_user_id, str(reference["connector_id"]), "viewer")
    except conn.ConnectorNotFound:
        raise CalendarEventReferenceNotFound(reference_id)
    return reference


def delete_references_for_session(db, session_id: str) -> int:
    """Called from `app/routers/sessions.py::delete_session` -- the D2-style minimal hook. Returns the
    count deleted (0 is a normal, non-error case -- a session with no calendar association)."""
    return db[COLLECTION].delete_many({"session_id": session_id}).deleted_count
