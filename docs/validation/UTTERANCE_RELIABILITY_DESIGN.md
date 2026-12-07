# Utterance reliability and loss-prevention: design investigation — 2026-12-09

Read-only design investigation, per owner instruction. No code changes, model execution, audio processing, or
deployment. All findings below are current-state reads of `relays_phase7c/`, `st_transcribe_app/`, and
`scriptliv_web/`; references are exact as of this inspection.

## 1. Every path where speech can be dropped silently

Two independent session implementations exist, with different (and differently incomplete) handling.

### `core/speaker_session.py` (the native-Parakeet, scheduled path)

Seven distinct non-success outcomes, all funneled through `_finish(rec, outcome, ...)` → `diag.flush_finish`:

| Outcome string | Cause | Line |
| --- | --- | --- |
| `dropped_not_pending` | VAD never reached `min_utterance_seconds` of detected speech | `speaker_session.py:134` |
| `dropped_expired_in_queue` | scheduler ticket expired before dispatch (congestion) | `:152`, via `_timeout_outcome` |
| `dropped_timeout_running` / `dropped_timeout` | final decode exceeded `FINAL_FLUSH_TIMEOUT_SECONDS` | `:156-160` |
| `dropped_cancelled_before_dispatch` / `dropped_cancelled` | connection torn down mid-flight | `:163-168` |
| `dropped_exception` | `transcribe_final` raised | `:171` |
| `dropped_send_exception` | final text existed but the websocket send itself failed | `:190` |
| `dropped_empty_text` | decode succeeded but returned `""` (this session's Gujarati case) | `:198` |

**All seven are gated behind `flush_diagnostics.enabled()`** (`core/flush_diagnostics.py:64`), which checks
`STT_FLUSH_DIAG_FILE` — unset by default, same opt-in convention as every other diagnostic log in this
codebase. **None of the seven ever sends anything over the websocket.** When the env var is unset (the default),
a drop leaves literally no trace anywhere, server or client.

### `core/streaming_session.py` (the EOU/streaming-worker path)

**Worse: zero diagnostic trace at all, not even opt-in.** Two silent paths:

- `reader()`, `kind == "final"`, `if text:` (`:119`) has **no `else` branch** — an empty final from the
  streaming engine is dropped with nothing recorded anywhere, not even behind a flag.
- `elif kind == "error":` (`:127-128`) only calls `logger.error(...)` — server log only, never reaches the
  client, never recorded in any structured diagnostic the way `speaker_session.py`'s drops at least can be.

**Summary**: at least 9 distinct silent-loss code paths across the two session types. The common thread the
owner named is exactly right: whether an utterance is lost to VAD, RMS, timeout, queue congestion, decode
failure, or send failure, the *client-visible behavior is identical* — nothing happens — so a user cannot tell
"my connection is healthy and I said nothing" apart from "I said something and it vanished."

## 2. How to identify and report each drop — proposed wire message

### The critical de-risking fact, confirmed by reading both clients

`core/protocol.py`'s existing convention (`refine_message`, line 21-24) is: a message with `"type"` set to
something the client doesn't specifically handle, and **no `"text"` key**, is safely ignored by current clients
without any client-side change. Verified directly in both parsers:

- **Flutter** (`st_transcribe_app/lib/services/live_transcript_parser.dart:22-44`): checks `data['type'] ==
  'ended'`, then `'refine'`, then falls through to `text = data['text']` — `if (text == null || text.isEmpty)
  return;`. A message with an unrecognized `type` and no `text` key hits this line and returns, doing nothing.
- **Web** (`scriptliv_web/lib/transcript-parser.ts:30-40`): identical structure — `d.type === "ended"`, then
  `"refine"`, then `text = d.text` with an empty-string early return.

**This means a new message type can be added to the relay and shipped today with zero risk to either existing
client** — old clients silently ignore it, exactly like `refine` was once rolled out. Client-side handling can
follow on its own schedule without coordinating a simultaneous deploy.

### Proposed message shape

```json
{"type": "unclear", "seq": <int>, "reason": "too_quiet" | "too_short" | "decode_failed" | "timeout" | "connection"}
```

- `seq`: a per-session monotonic counter, same role `store_seq`/`refine_message`'s `seq` already plays for
  dedup/ordering — gives the client a stable key.
- `reason`: a small closed set of user-meaningful categories, not the internal outcome strings in section 1
  verbatim (those are implementation detail; a client shouldn't need to know what
  `dropped_cancelled_before_dispatch` means). A plausible mapping: `dropped_not_pending`/too-few-speech-seconds
  → `too_short`; an RMS-driven silence classification → `too_quiet` (needs the buffer to additionally expose
  *why* speech_s stayed low, not just that it did — a small, identified gap, not a blocker); `dropped_empty_text`
  → `decode_failed`; the timeout/queue outcomes → `timeout`; `dropped_exception`/`dropped_send_exception` →
  `connection`.
- Deliberately **no audio, no transcript text, no raw VAD numbers** in the wire message — see section 5.

### Client-side rendering, consistent with the owner's explicit requirement

> "A failed transcription must not be presented as successfully transcribed text. The interface should
> distinguish a detected but untranscribed utterance from ordinary transcript content."

Both clients already have a dedicated callback for a non-text-replacing event (`onRefine`, which swaps a line in
place without ever being confused for a fresh final). The same pattern extends cleanly: an `onUnclear` callback
that the UI renders as a distinct, non-editable placeholder marker (e.g., a small inline icon/gap indicator at
the position in the transcript timeline where it occurred) — never inserted into the editable transcript text
itself, so it can never be mistaken for, exported as, or silently merged into real transcribed content.

## 3. Client wiring — Web and Flutter (covers Android)

Both clients follow an identical layered pattern already, confirmed by reading the actual wrapper classes:

- **Flutter**: `TranscriptionClient`/`ViewerClient` (`st_transcribe_app/lib/services/transcription_client.dart:66`,
  `viewer_client.dart:50`) each expose `Stream<({String original, String refined})> get onRefine` backed by a
  `StreamController`, fed from `LiveTranscriptParser`'s `onRefine` callback.
- **Web**: `live-client.ts:30,177` exposes `onRefine` as a plain callback, same role.

Adding `onUnclear` (Dart: `Stream<({int seq, String reason})>`; TS: `onUnclear?: (seq: number, reason: string) =>
void`) is a direct structural copy of the existing `onRefine` wiring in both places — same file, same pattern,
same risk profile. No new client architecture needed.

## 4. Avoiding duplicate notifications

Two distinct duplicate risks, both already have an established precedent in this codebase to reuse rather than invent:

- **Reconnect replay**: `refine_message`'s own docstring already solves the analogous problem — "clients need
  not count finals (joins, reconnects)" by keying off `original` text rather than a position counter. For
  `unclear`, the `seq` counter should be scoped and persisted the same way `store_seq` is (per-session, assigned
  once, never reused) — a client that reconnects and receives transcript history replay should be able to use
  `seq` to recognize "I already showed this" exactly as it already must for finals/refines today, not a new
  mechanism.
- **Multiple internal retries producing one logical drop**: e.g., a job that times out in the scheduler queue
  and is also later cancelled should surface as *one* client-visible `unclear` event, not two. This argues for
  emitting the wire message at the single `_finish()` call site that already exists (one call per flush
  attempt, confirmed in section 1's table — every outcome funnels through exactly one `_finish` call), rather
  than at multiple points in the retry logic.

## 5. Privacy — no raw audio, minimal diagnostic surface

The existing `flush_diagnostics.py` module already demonstrates the right shape: `flush_start`/`flush_finish`
records `speech_s`, `silence_s`, `buffer_bytes`, `outcome`, timestamps — **never raw PCM, never decoded text for
a drop** (there is no text to include for most drop reasons anyway). The gap isn't the diagnostic record's
content; it's that it (a) only exists when opt-in, and (b) never reaches the client. The wire message in section
2 is even narrower than the existing server-side diagnostic record — just `seq` and a closed-set `reason`, no
numeric VAD internals (`speech_s`/`silence_s` values are implementation detail a client has no use for and
shouldn't need to interpret).

## 6. Testability without loading an ASR model

Every component above is independently synthetic-testable, same posture as `core/refiner.py`'s existing test
suite (`tests/test_refiner.py`, all synthetic, no model):

- **Server-side**: a fake engine/scheduler returning `""`, raising, or timing out (the existing `FakeStream`/
  `FakeEngine` pattern in `tests/test_refiner.py` already does exactly this) can drive every one of the 7+2
  outcomes in section 1 and assert the new `unclear` message is sent with the right `reason` — no model, no
  audio, pure synthetic event injection.
- **Client-side**: both `LiveTranscriptParser`/`transcript-parser.ts` already have dedicated unit test files
  (`st_transcribe_app/test/live_transcript_parser_test.dart` exists, confirmed) that feed raw JSON strings and
  assert callback behavior — adding `unclear` cases there is a direct extension of that existing file's pattern,
  no app, no websocket, no backend needed to test the parsing/dedup logic itself.

## Open items for the owner, not resolved here

1. **The `reason` taxonomy in section 2 is a first draft**, not finalized — in particular, distinguishing
   `too_quiet` from `too_short` cleanly requires `UtteranceBuffer` to expose *why* `speech_s` stayed low (RMS-vs-
   duration), which it doesn't do explicitly today; this is a small, identified implementation gap, not a
   design blocker.
2. **UI treatment** (icon, inline gap marker, tooltip, etc.) is a product/design decision, not an engineering one
   — intentionally left unspecified here.
3. Whether `unclear` should be sent to the **viewer** role as well as the speaker (viewers currently only ever
   receive `refine`/`final`/`ended`, per `viewer_client.dart`) is an open product question.
4. This document does not estimate implementation size/timeline — that would require scoping actual code changes,
   out of bounds for a read-only investigation.

No source files were modified. No model was loaded. No audio was processed. Nothing committed or pushed.
