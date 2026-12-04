# Generation fencing across mixed versions: findings, reproduction, proposed fix

Status: analysis and proposal only. **Nothing here is implemented**, and no source file was changed for it.
Not a blocker for a controlled single-version local validation (owner decision 4). It matters before any rolling or
mixed-version rollout (API replicas or relay instances at different versions at the same time).

## What fencing does today (same version on both sides)

- `POST /internal/v1/sessions/start` (`scriptliv_api/app/routers/internal.py:40-52`) mints a random `generation` for each
  admitted speaker connection, stores it on the session row, and returns it.
- The relay keeps it on `BillingContext` and echoes it on every usage report (`relays_phase7c/core/billing.py:77-79, 164-166`).
- `POST /internal/v1/usage` (`internal.py:91-105`) treats a report as stale only when **all** hold: the report carries a
  generation, the row has one, and they differ. A stale report is still billed (the audio was spoken) but cannot close,
  reopen or extend anything; a stale live report is told `allowed: false, reason: "superseded"`, which stops that connection.
- Same-version behaviour is covered by `scriptliv_api/tests/test_api.py` lines 267-370.

## The gaps (all reproduced, see below)

The "treated as current when either side has no generation" rule was chosen so a rolling deploy keeps working
(`internal.py:92-93`). It means fencing is only as strong as the weakest participant.

| # | Mix | What happens | Effect |
|---|---|---|---|
| G1 | New API, a relay that does not send a generation | The old relay's superseded connection sends a late final with no generation. It is considered current. | Closes the session of the connection that replaced it. History shows it ended and editable while still live; the new connection's next live report reopens it. |
| G2 | One API replica without fencing in the pool | That replica's `/start` does not rotate the stored generation and returns none. The old connection's late final carries the old generation, which still equals the row's. | Same result as G1, and the new connection is unfenced too. |
| G3 | New relay, API without fencing | No generation issued or sent. | Works; same as before the feature. No regression. |
| G4 | Any | No version or capability signal in either direction. | A relay cannot refuse to run against an API that does not fence; the API cannot refuse an unfenced report. The gaps are silent. |

Assumptions to confirm: that production (or the staging environment) can ever run more than one API replica or relay
instance at once, and that the relay is restarted with each deploy. If the fleet is one API process and one relay,
G1 and G2 only exist for the seconds of a restart. That is not known from the repository.

## Reproduction

`docs/validation/repro_fencing_mixed_version.py` (4 tests; passes while the gaps exist). In-process API on mongomock, no
relay, no ASR, no secrets, no network:

```
cd scriptliv_api
python -m pytest ../docs/validation/repro_fencing_mixed_version.py -q -p no:cacheprovider
```

Result on 2026-12-04: 4 passed (G1, G2 demonstrate the stale-final-ends-live-session behaviour; G3, G4 confirm degradation
and the missing signal). The old-API step in G2 is simulated by performing the write the pre-fencing `/start` made
(upsert without touching `generation`); it was not run against an old API build.

Manual two-process reproduction (not run; needs a relay that sends no generation, which exists only as an older build):
start the API, connect a speaker through the old relay, reconnect the same session through a new relay, then let the old
relay's connection close; observe `ended_at` set on the session while the new connection is still streaming.

## Proposed fix (separate change, not made)

Principle: make the weakest link visible, then make strictness a switch that is turned on only once every participant
supports it.

1. **Capability signal (additive, backward compatible).**
   - API `/sessions/start` response adds `"fencing": 1`. The relay stores it.
   - Relay usage reports add `"fencing": 1` when it sends a generation. API ignores it today; later it can log mixes.
2. **Strict mode on the API** (`SCRIPTLIV_REQUIRE_GENERATION=1`, default off). With it on, a report without a generation
   for a row that has one is treated as stale (billed, never closes or extends). Keeps G1 closed once all relays upgrade.
3. **Strict mode on the relay** (`STT_REQUIRE_FENCING=1`, default off). With it on, if `/start` allows but returns no
   generation, the relay refuses the connection with a clear reason instead of running unfenced. Closes the relay-side half
   of G3/G4 once the API is upgraded.
4. **Rotate-or-clear on every admission.** The API's `/start` already `$set`s a fresh generation; keep that, and have strict
   mode also record `fencing_version` on the row so an unfenced admission (G2) is detectable (row says fenced, report says not).
5. **Rollout order** (documented, enforced by the switches): API with 1 first and drained of old replicas, then relays with 1,
   verify with logs that no unfenced report arrives, then enable strict mode on API, then on relay. Rollback: switch strict
   mode off (single env var each); no data migration; the row field is additive and ignored by older code.
6. **Not proposed:** changing the "no generation means current" default. Flipping it before every relay is upgraded would make
   old relays unable to end their sessions.

## Tests the fix needs

- API: report without a generation is current by default, stale under strict mode; `fencing` echo on `/start`.
- API: invert G1 and G2 in `repro_fencing_mixed_version.py` into assertions of the fenced behaviour under strict mode.
- Relay: `/start` allowed with no generation is refused under `STT_REQUIRE_FENCING=1`, admitted without it (extend
  `relays_phase7c/tests/test_session_lifecycle.py`, which already covers send/omit of the generation).
- A mixed-version rollout drill on staging data only (two API processes at different versions, one relay), after owner approval.

## Out of scope

Viewer-share generations (`/sessions/viewable`) are a different mechanism and are fail-closed on a missing field
(`relays_phase7c/tests/test_viewer_gate.py:220`); they are not affected by the gaps above.
