"""P3.3 Workstream C (OWNER AUTHORIZED 2026-12-29) -- meeting-preparation read view. Assembles a
consolidated, evidence-grounded view of an existing session for display before/around a meeting, using
ONLY the existing Phase 2 artifact pipeline (`app/intelligence.py`, unmodified) and the existing Workstream
B `CalendarEventReference` (`app/calendar_events.py`, unmodified) -- no parallel intelligence pipeline, no
new artifact type, no new calendar permission, no write of any kind to Google Calendar or Jira.

Authorization: identical to `app/calendar_events.py`'s own session-ownership check (`owner_id` on
`sessions`) -- a caller may only prepare a session they personally own. This module does not introduce a
new authorization primitive.

Missing-data discipline (P3.1 SS9's "do not invent" principle, applied literally): every artifact type is
reported either with its real, existing content (via `intelligence.to_response`, unmodified -- same
content/version/correction/evidence shape every other artifact consumer already sees) or explicitly marked
`{"available": False}` -- never a generated placeholder, never silently omitted from the response shape.

Calendar context: read-only lookup of whatever `CalendarEventReference` already exists for this session
(Workstream B, unmodified) -- this module never calls Google's API itself and never creates, updates, or
suggests a NEW association. Because Workstream B's own design only ever creates a reference for an
unambiguous, explicitly-authorized match (an ambiguous candidate set is never persisted), a reference found
here is BY CONSTRUCTION already confirmed -- there is no code path in this module that could report an
ambiguous match as confirmed, because this module never evaluates ambiguity at all; it only reads what
Workstream B already decided.

Known, explicitly flagged limitation (not silently worked around): `CalendarEventReference` does not
persist the provider's own event `status` (SS10's approved field list has no such field, and this
workstream's own authorization does not permit changing that schema) -- so this module cannot proactively
detect whether a referenced event has been cancelled SINCE the reference was last refreshed. It reports the
reference's cached fields honestly, labeled with their own `updated_at` ("last known as of"), rather than
implying they reflect the event's current live state. See this workstream's own documentation for the full
reasoning and the two possible resolutions (a schema addition, or a live-refresh call), neither decided
here.

"Previous meeting context" (the one piece of requested content this module does NOT populate): there is
no reliable, non-title-based signal anywhere in the current data model for "this is a later occurrence of
the same recurring meeting" -- `CalendarEvent`/`CalendarEventReference` do not carry Google's own
`recurringEventId` (Workstream A's adapter does not request it, and is not touched by this workstream).
Matching by title alone would violate this project's own repeated, explicit instruction never to rely on
titles for identity. This module reports this section as unavailable, with the reason stated, rather than
inventing a weak heuristic."""
from __future__ import annotations

from . import calendar_events
from . import intelligence


class MeetingPreparationNotFound(Exception):
    """Raised for a nonexistent session or an unauthorized caller -- indistinguishable from each other,
    same discipline as `conn.ConnectorNotFound`/`calendar_events.CalendarEventReferenceNotFound`."""


def _session_owned_by(db, session_id: str, user_id: str) -> dict | None:
    """Same convention `app/routers/sessions.py::_owned` and `app/calendar_events.py::_session_owned_by`
    already use -- replicated rather than imported across modules, same precedent as the second module's
    own docstring already explains."""
    return db.sessions.find_one({"session_id": session_id, "owner_id": user_id})


def _artifact_section(db, session_id: str, artifact_type: str) -> dict:
    doc = intelligence.get_artifact(db, session_id, artifact_type)
    if doc is None:
        return {"type": artifact_type, "available": False}
    response = intelligence.to_response(doc)
    response["type"] = artifact_type
    response["available"] = True
    return response


def _calendar_context(db, session_id: str) -> dict:
    reference = db[calendar_events.COLLECTION].find_one({"session_id": session_id})
    if reference is None:
        return {"status": "none"}
    connector = db.connectors.find_one({"_id": reference["connector_id"]})
    return {
        "status": "confirmed",
        "external_event_id": reference["external_event_id"],
        "title": reference["title"],
        "start": reference["start"],
        "end": reference["end"],
        "all_day": reference["all_day"],
        "time_zone": reference["time_zone"],
        "attendee_count": reference["attendee_count"],
        "last_known_as_of": reference["updated_at"],
        "connector_status": connector["status"] if connector is not None else "deleted",
    }


def prepare_meeting(db, caller_user_id: str, session_id: str) -> dict:
    """The one entry point. Raises `MeetingPreparationNotFound` for a nonexistent session or a session the
    caller does not personally own -- never partial data for an unauthorized caller."""
    session = _session_owned_by(db, session_id, caller_user_id)
    if session is None:
        raise MeetingPreparationNotFound(f"session_id={session_id} not found or not owned by caller")

    return {
        "session_id": session_id,
        "title": session.get("title") or "Untitled session",
        "started_at": session.get("started_at"),
        "ended_at": session.get("ended_at"),
        "calendar_context": _calendar_context(db, session_id),
        "previous_meeting_context": {
            "available": False,
            "reason": "no reliable, non-title-based signal exists in the current data model to identify a "
                      "prior occurrence of the same recurring meeting (Google's own recurringEventId is not "
                      "yet captured by the Workstream A adapter); not implemented via title matching, which "
                      "this project explicitly treats as unreliable for identity",
        },
        "artifacts": {t: _artifact_section(db, session_id, t) for t in sorted(intelligence.ARTIFACT_TYPES)},
    }
