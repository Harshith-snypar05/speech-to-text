# Phase 0 — Consent and recording-visibility UX requirements

Status: DRAFT requirements (first committed in `0adae4f`). Not implemented. Nothing here is legal advice. **Every user-facing sentence in this document is placeholder text, and every jurisdictional point is a question for a lawyer.** Items tagged `[LEGAL]` must not ship until a lawyer has approved the wording and the obligations behind it.
Baseline `reliability-refactor` @ `a46c582`. Date 2026-12-03. Scope follows D-02 and D-03: web and Android, English only, no raw-audio storage (D-05).

## 1. Current state (VERIFIED by reading, not by running the apps)

- Terms (`terms/page.tsx:52`) and the in-app help tell the user to record only people who know and to get consent themselves.
- The web record page shows a "Recording" status to the speaker (`record/page.tsx:22`).
- No acknowledgement step is stored before first recording; no per-session prompt; no indicator on the shared-link viewer `/s/[token]` that a live transcript is being produced and shared; no access log for shared links; no per-share expiry.
- Sharing is off by default and user-initiated; the token is 128-bit random.

Spec principle: consent by design. D-07 already requires sharing to stay explicit and revocable.

## 2. Requirements

IDs are for traceability. "Must" means required before any external user records; priorities are mine and need owner approval.

### A. First-recording acknowledgement

| ID | Requirement |
|---|---|
| A1 | Before a user's first recording on any client, show a blocking acknowledgement. Recording cannot start until accepted. |
| A2 | The acknowledgement states, in plain language, that the user is responsible for informing other people whose voices will be captured, and links to the Terms and Privacy pages. `[LEGAL]` wording |
| A3 | Store, per account: acknowledgement version, accepted-at timestamp, client type and app version. Do not store audio, IP address or transcript text in this record unless the lawyer asks for it. |
| A4 | Re-prompt when the acknowledgement version changes. Versions are tracked content, so a change is deliberate. |
| A5 | Same text and behaviour on web and Android; storing the acknowledgement server-side means a second device does not skip it. |
| A6 | Pressing "decline" returns to the previous screen; nothing is recorded or sent. |
| A7 | Account deletion removes the acknowledgement record with the rest of the account data (extend the deletion cascade; backups follow the retention rule in the Atlas document). |

### B. Recording-state visibility (speaker side)

| ID | Requirement |
|---|---|
| B1 | While audio is being captured, a persistent, unmistakable indicator shows on the recording screen (not only a small status word). |
| B2 | Web: the tab title changes while recording (for example a prefix), so the state is visible when the tab is in the background. |
| B3 | Android: capture in the background must run under a foreground service with a visible notification that says recording is active, with a stop action. This also meets platform rules for microphone use. |
| B4 | The indicator shows whether the session is currently shared, and offers one tap to stop sharing. |
| B5 | Indicator meets accessibility needs: not colour only; announced to screen readers; sufficient contrast. |
| B6 | If the connection drops, the indicator says audio is not being captured or sent; it must never show "recording" while nothing is being captured. |

### C. Shared-viewer notification

| ID | Requirement |
|---|---|
| C1 | The public viewer page (`/s/[token]`) and the Flutter viewer show a banner that this is a live transcript shared by the account owner. Whether it must name the owner is `[LEGAL]` and a privacy question. |
| C2 | The banner states whether the session is still live or has ended. |
| C3 | When the owner turns sharing on, a confirmation dialog explains who can open the link ("anyone with the link"), that a stored transcript becomes readable, and that stopping sharing revokes access. `[LEGAL]` wording |
| C4 | Revocation is immediate and the viewer shows a clear "no longer shared" state, not a blank page. (**Not preserved on the relay path today**: see §7 and N-13. It holds only for the REST `/s/[token]` path. Keep the REST behaviour tested.) |
| C5 | Share links need an expiry option and an access log (who opened it, when) before launch; both are D-07 open items. A log of viewer visits is itself personal data: coordinate with the privacy policy. `[LEGAL]` |
| C6 | Optional, needs a privacy decision: show the owner how many viewers are connected. Do not build until approved. |

### D. Helping the owner inform participants

| ID | Requirement |
|---|---|
| D1 | A copyable sentence the user can read out or paste into a meeting invite ("this meeting is being transcribed"). Text is a `[LEGAL]` placeholder. |
| D2 | The help screen explains where the indicator appears. |
| D3 | No claim in the UI or marketing that the product "handles consent" or "ensures compliance". |

## 3. Out of scope for V1 (D-03, D-05)

Meeting-bot announcements, per-participant consent capture, diarised speaker consent, audio retention consent. They return only with those features.

## 4. Data and API impact (design notes, not implemented)

- New account field or collection for the acknowledgement record (version, timestamp, client, app version); one write endpoint and one read on `/me`.
- A shared-link access log would add a collection with a retention rule; it must be covered by deletion.
- No change to the relay or the audio path.

## 5. Acceptance tests (when later approved)

- New user cannot start a session until acceptance is stored; a second device is not re-prompted for the same version.
- Version bump re-prompts.
- Deleting the account removes the acknowledgement.
- Tab title changes on record start and reverts on stop; Android notification appears in background and stops with the session.
- Viewer banner is present for a live and an ended session and absent after revocation (replaced by the revoked state).
- Indicator never reads "recording" while the socket is down (simulate a drop).
- Automated accessibility check on the indicator and banner.

## 6. Questions for the lawyer (not answered here)

1. Recording and transcription rules in each launch market, including whether participants must be told or must agree, and who bears that duty (user or ScriptLiv).
2. Whether the acknowledgement as drafted is sufficient and how it must be recorded and retained.
3. Whether a viewer banner must name the owner, and what the shared-link access log means for privacy notices.
4. Data-protection implications of any acknowledgement or access-log record, and its retention.
5. Wording of A2, C3 and D1.
6. Whether any of this interacts with hosting regions (see `PHASE0_ATLAS_REGION_AND_BACKUP.md`).

## 7. Code-read findings 2026-12-03 (nothing run on a device; nothing changed)

Every statement below carries one of three labels. **[V] Verified from source inspection:** read in the code, line cited. **[I] Inferred from the code, not tested:** follows from [V] facts but no run has confirmed it. **[P] Production behaviour not verified:** depends on live data or deployment state that was not examined. The relay SQLite and relay viewer findings are the ones where the labels matter most: we know what the inspected code does, not which historical records exist in production.

**Corrects §1 and C4: relay viewer path (N-13)**
- **[V]** `session_manager.handle_viewer` checks that the session id is well-formed and, only where an access code was set for the session (in memory, or persisted in the relay SQLite `transcripts.db`), that the viewer supplied that code (`session_manager.py:67-70`). It does not check share state or deletion. It replays history from relay SQLite.
- **[V]** The web recorder connects with `role`, `session` and `token` only (`live-client.ts:103-105`), so web-recorded sessions have no access code. Flutter sessions use an 8-character code, which is also enforced after the speaker disconnects.
- **[V]** Session ids are client-generated: web `sl-` plus 12 characters (about 62 bits), Flutter 10 characters (about 52 bits).
- **[I]** Revoking a share or deleting a transcript through the API does not stop relay viewing or replay: for web-recorded sessions, anyone holding the session id; for coded sessions, anyone holding the id and the code. C4 and D-07 ("revocation preserved") hold only for the REST `/s/[token]` path.
- **[V]** Relay SQLite has no owner column and no pruning code was found (N-12).
- **[P]** Not verified: which sessions exist in the production relay SQLite, whether any session ids have been shared or leaked, whether any viewer has used this path, and whether the container's SQLite file survives a restart (N-14).
- The public Privacy and delete-data wording needs `[LEGAL]` review against this behaviour.

**Additional findings**
- **[V]** C3 is not met: turning sharing on in the web history screen calls the API directly with no confirmation (`history/[id]/page.tsx:35`).
- **[V]** Registration stores no terms acceptance (`account.py:58-59`). The "By creating an account you agree" text at `auth-forms.tsx:127` is implicit.
- **[V]** Neither the web viewer nor the Flutter viewer (`viewer_screen.dart`) says the transcript was shared by its owner. Beyond a Live or Ended badge there is no banner.
- **[V]** The delete-account copy does not mention records that deletion retains (N-12).

**ABSENT [V] (searched in code, not found)**
- first-recording acknowledgement
- web tab-title change while recording
- Android foreground service (the manifest declares only `RECORD_AUDIO`)
- viewer banner
- share expiry
- share access log

**[P] Not verified**
- Android background-recording behaviour on a real device
- requirement B6
- production relay data (see above)

No fix is approved. The requirements above remain a draft for the owner and a lawyer.
