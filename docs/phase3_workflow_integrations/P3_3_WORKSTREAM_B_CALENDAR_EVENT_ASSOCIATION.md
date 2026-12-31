# P3.3 Workstream B — Calendar Event / Session Association

**Status: reconstructed 2026-12-31 after an unrelated environment event wiped the uncommitted worktree
(`/tmp` was cleared; nothing here had ever been committed). Rebuilt from this engagement's own conversation
record and re-verified in full.** Owner review previously passed for this workstream prior to the data
loss; this reconstruction reproduces the same design and passes the same category of tests.

## Architecture

`app/calendar_events.py` — `CalendarEventReference` links a calendar event to zero-or-one ScriptLiv
session. Personal-by-default ownership, denormalized (`owner_canonical`) from the owning connector, but the
denormalized field is never itself the authorization check — every decision funnels through the existing
`app.connectors.get_connector_for_caller`.

`associate_calendar_event` is the one entry point: atomic `find_one_and_update(upsert=True)` keyed on
`(connector_id, external_event_id)` for idempotency/duplicate-prevention. Requires BOTH admin-level
connector authorization AND personal session ownership independently — sessions pre-date P3.2 and have no
workspace concept, so this is a genuine architectural tension resolved by requiring both checks rather than
inventing a new, parallel scheme. Refuses to CREATE a new reference to a cancelled event, but allows
UPDATING an existing one.

`find_candidate_events_for_session` is a pure, stateless time-window-overlap matching function — never
auto-picks when ambiguous, never uses title for matching, excludes cancelled and all-day events.

A reference survives connector revocation (revocation only deletes `ConnectorCredential` rows, never this
collection). A reference is deleted when its session is deleted — one new line in
`app/routers/sessions.py::delete_session`, same D2-style minimal-hook precedent P3.2.3 established.

## Files

- `app/calendar_events.py` (new)
- `app/db.py` (+3 indexes: unique `(connector_id, external_event_id)`, sparse `session_id`, `owner_canonical`)
- `app/routers/sessions.py` (+1 import, +1 line in `delete_session`)
- `tests/test_calendar_events.py` (new, 25 tests)

## Test results (this reconstruction)

`pytest tests/test_calendar_events.py` → **24 pure-logic/integration tests pass standalone; the 25th
(router-level cascade-on-delete test) requires Workstreams C/D's routers to exist, since `app/main.py`
already imports them — passes once the full backend is assembled** (confirmed in the full-suite run, §
below). Covers: valid association, field minimization, duplicate/idempotency (including a real
`threading.Barrier(2)` concurrency test), connector-side and session-side authorization, cancelled-event
refusal vs. update-allowed, changed metadata, timezone/all-day, invalid identifiers, the full
ambiguous-matching pure-function suite (none/unambiguous/ambiguous/cancelled-excluded/all-day-excluded/
title-never-used/tolerance-window), revocation retention, session-deletion cascade (both the isolated
function and end-to-end via the real router), and authorized-read access control.

## Known limitation

No live Google Calendar call is made by this module — it only persists and reads what a caller explicitly
supplies. Suggesting new unconfirmed candidates via a live API call was not implemented (Workstream C's own
documented scope boundary).
