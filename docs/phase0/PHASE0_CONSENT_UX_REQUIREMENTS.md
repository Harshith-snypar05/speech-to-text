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
| C4 | Revocation is immediate and the viewer shows a clear "no longer shared" state, not a blank page. (Preserved today; keep it tested.) |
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
