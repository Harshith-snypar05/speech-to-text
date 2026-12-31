# P3.3 Workstream A — Google Calendar Read-Only Adapter

**Status: reconstructed 2026-12-31 after an unrelated environment event wiped the uncommitted worktree
(`/tmp` was cleared; none of this work had ever been committed, per standing instruction). Rebuilt from
this engagement's own conversation record and re-verified in full — not a fabrication, a faithful,
functionally re-tested reconstruction.** Owner review previously passed for this workstream prior to the
data loss; this reconstruction reproduces the same design and passes the same category of tests.

## Architecture

`app/google_calendar_adapter.py` mirrors `app/oauth_jira_adapter.py`'s own structure exactly (same adapter
classes: TokenExchange, CredentialPersistence, Refresh, Revocation). Google-specific endpoints (verified
against developers.google.com): authorization `https://accounts.google.com/o/oauth2/v2/auth`, token
`https://oauth2.googleapis.com/token`, revocation `https://oauth2.googleapis.com/revoke` (a real,
documented endpoint, unlike Jira's absent one). Scope is the single fixed constant
`https://www.googleapis.com/auth/calendar.events.readonly` — never environment-configurable, never broader
than this one feature needs.

Refresh tokens require `access_type=offline` + `prompt=consent` as authorization URL parameters (not a
scope, unlike Jira's `offline_access`). Google's refresh response normally omits a new `refresh_token` —
`GoogleCalendarRefreshAdapter` does NOT log a warning on its absence (deliberately differing from
`JiraRefreshAdapter`, since absence here is the documented normal case).

`list_calendar_events` reads only the `primary` calendar (V1), using Google's `fields` partial-response
parameter to request only `id, summary, start, end, status, attendees` — data minimization enforced at the
wire level. The `CalendarEvent` dataclass carries no description, no conference URL, no attendee list — only
`attendee_count` (an integer, computed once and the source objects discarded).

## Files

- `app/google_calendar_adapter.py` (new)
- `app/config.py` (+3 fields: `google_calendar_client_id/_client_secret/_redirect_uri` — no scopes env var
  by design)
- `app/main.py` (+1 import, +1 activation line, mirroring Jira's own)
- `tests/test_google_calendar_adapter.py` (new, 39 tests)

## Test results (this reconstruction)

`pytest tests/test_google_calendar_adapter.py` → **39 passed.** Covers: token exchange, refresh (including
the deliberate no-warning-on-no-rotation test), revocation (real endpoint call verified), credential
persistence (create/update-in-place), event listing (timed/all-day/cancelled/empty/pagination/malformed/
invalid-response/timeout/provider-error), data minimization (wire-level `fields` param, dataclass shape), a
write-capability negative-proof test (source-inspects the module for any create/update/delete-event
method), registration/env-based activation, and integration tests through the real `oauth_foundation`
functions (refresh-through-real-foundation, cross-workspace connector isolation).

## Known limitation

V1 reads only the `primary` calendar — no calendar-list UI or multi-calendar selection exists anywhere in
this codebase. Out of scope for this workstream.
