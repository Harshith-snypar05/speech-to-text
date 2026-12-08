"""Generic VAD-buffered speaker loop shared by all three relays. Only the
engine's transcribe_final/transcribe_partial differ between them -- this
owns the session orchestration: feeding audio into the VAD buffer,
triggering flushes, running the partial-preview cycle for engines that
support it, and guaranteeing the final utterance is never lost on
disconnect (awaited, not fire-and-forget).
"""
import asyncio
import json
import logging
import itertools
import time

import websockets

from . import flush_diagnostics as diag
from . import mongo_mirror, transcript_store
from .audio_processor import UtteranceBuffer
from .billing import close_params
from .config import BYTES_PER_SAMPLE, FINAL_FLUSH_TIMEOUT_SECONDS, PARTIAL_CYCLE_SECONDS, SAMPLE_RATE, SESSION_MAX_DURATION_SECONDS
from .scheduler import FinalExpired, JobTicket
from .protocol import final_message, partial_message, refine_message, unclear_message
from .session_manager import SessionRegistry
from engines.base_engine import TranscriptionEngine

logger = logging.getLogger(__name__)
_CONN_IDS = itertools.count(1)


def _ticket_fields(ticket) -> dict:
    """Scheduler timing for the flush diagnostic record (empty for engines without a scheduler)."""
    if ticket is None:
        return {}
    return {"sched_state": ticket.state, "queue_wait_s": _r(ticket.queue_wait_s), "infer_s": _r(ticket.infer_s),
            "sched_abandoned": ticket.abandoned}


def _r(x):
    return None if x is None else round(x, 4)


def _timeout_outcome(ticket) -> str:
    """Which kind of final timeout this was. Plain 'dropped_timeout' when there is no scheduler ticket."""
    if ticket is None:
        return "dropped_timeout"
    if ticket.state in ("expired_in_queue", "queued"):
        return "dropped_expired_in_queue"
    if ticket.state == "cancelled_before_dispatch":
        return "dropped_cancelled_before_dispatch"
    return "dropped_timeout_running"


# 2026-12-09 (docs/validation/UTTERANCE_RELIABILITY_DESIGN.md): maps internal outcome strings to the small,
# closed client-facing reason set in protocol.unclear_message. "dropped_not_pending" is handled separately
# (_not_pending_reason) since distinguishing too_short/too_quiet needs extra context beyond the outcome string.
_UNCLEAR_REASON_MAP = {
    "dropped_expired_in_queue": "timeout",
    "dropped_timeout_running": "timeout",
    "dropped_timeout": "timeout",
    "dropped_cancelled_before_dispatch": "connection",
    "dropped_cancelled": "connection",
    "dropped_exception": "decode_failed",
    "dropped_send_exception": "connection",
    "dropped_empty_text": "decode_failed",
}


def _not_pending_reason(total_s: float, min_utterance_seconds: float) -> str | None:
    """Distinguishes "not enough audio arrived at all" (too_short) from "audio arrived but RMS classified
    most/all of it as silence" (too_quiet) -- has_pending_utterance() already guarantees speech_s was below
    the floor when this is called, so the only new signal needed is how much total time was buffered. Reads
    buffer state captured before buffer.take() resets it; does not change MIN_UTTERANCE_SECONDS,
    SILENCE_RMS_THRESHOLD, or any other threshold value -- only reads existing state to pick a label.

    Returns None when total_s is exactly 0 -- nothing was buffered at all since the last flush (e.g. the
    trailing flush() on a clean disconnect with no leftover audio). That's the normal end-of-session state,
    not a lost utterance; _finish() treats None here as "don't emit or persist an unclear event," so this
    bookkeeping flush doesn't burn a real seq number or show up as a phantom gap for a later viewer replay."""
    if total_s == 0:
        return None
    return "too_short" if total_s < min_utterance_seconds else "too_quiet"


async def run_speaker_session(
    websocket,
    session_id: str | None,
    engine: TranscriptionEngine,
    buffer: UtteranceBuffer,
    registry: SessionRegistry,
    access_code: str | None = None,
    billing=None,
    refiner=None,
):
    words_sent = 0
    generation = 0  # bumped on every flush; lets a slow partial notice it's stale
    started_at = time.monotonic()
    # Diagnostic-only state (Phase 4). Never read by control flow.
    conn_id = next(_CONN_IDS)
    flush_seq = 0
    audio_bytes_received = 0
    scheduled = bool(getattr(engine, "supports_scheduling", False))

    async def send(payload: dict):
        try:
            await websocket.send(json.dumps(payload))
        except websockets.exceptions.ConnectionClosed:
            pass
        if session_id:
            await registry.broadcast(session_id, payload)

    async def partial_cycle():
        nonlocal words_sent
        if not engine.supports_partial:
            return
        while True:
            await asyncio.sleep(PARTIAL_CYCLE_SECONDS)
            if not buffer.has_pending_utterance():
                continue
            my_generation = generation
            try:
                if scheduled:
                    words = await engine.transcribe_partial(bytes(buffer.buffer), speaker_id=conn_id)
                else:
                    words = await engine.transcribe_partial(bytes(buffer.buffer))
            except Exception as e:
                logger.exception(f"partial transcription failed: {e}")
                continue
            if words is None:
                continue  # skipped by scheduler backpressure; the next cycle tries again
            if my_generation != generation:
                continue  # a flush happened while this was transcribing -- stale, drop it
            new_words = words[words_sent:]
            if new_words:
                words_sent = len(words)
                await send(partial_message(" ".join(new_words)))

    def make_refined_handler(store_seq, original):
        async def apply(refined):
            if transcript_store.update_event(session_id, store_seq, original, refined):
                await send(refine_message(store_seq, original, refined))
        return apply

    def _flush_reason() -> str:
        # Diagnostic classification only; mirrors UtteranceBuffer.add_chunk.
        if buffer.silence_s >= buffer.silence_hang_seconds and buffer.speech_s >= buffer.min_utterance_seconds:
            return "silence_hang"
        return "forced_cap"

    async def _finish(rec, outcome, *, unclear_reason=None, **kw):
        diag.flush_finish(rec, outcome, **kw)
        # 2026-12-09 (docs/validation/UTTERANCE_RELIABILITY_DESIGN.md): every non-success outcome gets exactly
        # one client-visible "unclear" event, sent from this single call site so a drop is never silently
        # invisible (previously: only an opt-in diagnostic file, never the client) and never double-sent (one
        # _finish call per flush attempt, confirmed by inspection -- see the design doc's section 1 table).
        # Best-effort, same as flush_diagnostics.flush_finish's own try/except Exception: a few of this
        # function's call sites are themselves inside an exception handler for a connection that may already
        # be broken (e.g. dropped_send_exception); this must never raise and mask or replace that original error.
        # dropped_not_pending with unclear_reason explicitly None means _not_pending_reason found total_s==0
        # (nothing buffered at all) -- not a reportable gap. Every other outcome never passes unclear_reason,
        # so this only ever suppresses that one specific, genuinely-empty case.
        if outcome == "dropped_not_pending" and unclear_reason is None:
            return
        if outcome != "final_sent":
            reason = unclear_reason or _UNCLEAR_REASON_MAP.get(outcome, "connection")
            # 2026-12-08: seq is persisted (transcript_store.record_unclear_event), derived from that table's
            # own history per session_id -- same reason record_event's store_seq already survives a reconnect
            # instead of resetting. flush_seq (in-memory, resets every connection) is only a fallback for the
            # no-session_id case, where there is nothing to persist against anyway.
            # 2026-12-08 (owner review of 82570a6): persistence and live delivery are now in SEPARATE
            # try/except blocks. Previously one block covered both -- an exception from record_unclear_event
            # (anything beyond the handled "blocked" None return, e.g. a genuine DB error) silently discarded
            # the live send too, even though a perfectly healthy websocket was still connected and had nothing
            # to do with why persistence failed. Verified directly: before this fix, a simulated persistence
            # exception meant the live client received nothing at all.
            seq = flush_seq
            try:
                persisted_seq = transcript_store.record_unclear_event(session_id, reason) if session_id else None
                if persisted_seq is not None:
                    seq = persisted_seq
            except Exception:
                pass  # persistence failed -- fall back to the in-memory seq, still attempt the live send below
            try:
                await send(unclear_message(seq, reason))
            except Exception:
                pass

    async def flush(reason: str = "disconnect"):
        # Awaited everywhere it's called (including from the disconnect
        # path) so the last utterance of a session is never dropped by a
        # fire-and-forget task that outlives the connection teardown.
        nonlocal words_sent, generation, flush_seq
        generation += 1
        words_sent = 0
        flush_seq += 1
        pending = buffer.has_pending_utterance()
        # Snapshot before buffer.take() resets speech_s/silence_s to 0 -- needed by _not_pending_reason()
        # regardless of whether flush_diagnostics is enabled (that log is opt-in; this classification isn't).
        total_s_snapshot = len(buffer.buffer) / (buffer.sample_rate * buffer.bytes_per_sample)
        rec = diag.flush_start(conn_id, session_id, flush_seq, reason, audio_bytes_received,
                               buffer, buffer.sample_rate, buffer.bytes_per_sample, pending)
        if not pending:
            buffer.take()
            await _finish(rec, "dropped_not_pending", early_return="not_pending",
                          unclear_reason=_not_pending_reason(total_s_snapshot, buffer.min_utterance_seconds))
            return
        snapshot = buffer.take()
        t_decode = time.monotonic()
        if rec is not None:
            rec["decode_attempted"] = True
        ticket = None
        if scheduled:
            # Deadline is anchored at the original flush request: queue wait counts against it.
            ticket = JobTicket("final", conn_id)
            call = engine.transcribe_final(snapshot, speaker_id=conn_id,
                                           deadline=t_decode + FINAL_FLUSH_TIMEOUT_SECONDS, ticket=ticket)
        else:
            call = engine.transcribe_final(snapshot)
        try:
            text = await asyncio.wait_for(call, timeout=FINAL_FLUSH_TIMEOUT_SECONDS)
        except FinalExpired:
            logger.error("final expired in queue before dispatch; utterance dropped (never decoded)")
            await _finish(rec, "dropped_expired_in_queue", early_return="expired_in_queue",
                              decode_s=round(time.monotonic() - t_decode, 4), **_ticket_fields(ticket))
            return
        except asyncio.TimeoutError:
            outcome = _timeout_outcome(ticket)
            logger.error(f"final transcription timed out ({outcome}); utterance dropped")
            await _finish(rec, outcome, early_return="timeout",
                              decode_s=round(time.monotonic() - t_decode, 4), exception="TimeoutError",
                              **_ticket_fields(ticket))
            return
        except asyncio.CancelledError:
            await _finish(rec, "dropped_cancelled_before_dispatch" if ticket is not None
                              and ticket.state in ("cancelled_before_dispatch", "expired_in_queue", "queued")
                              else "dropped_cancelled",
                              early_return="cancelled", decode_s=round(time.monotonic() - t_decode, 4),
                              **_ticket_fields(ticket))
            raise
        except Exception as e:
            logger.exception(f"final transcription failed: {e}")
            await _finish(rec, "dropped_exception", early_return="exception",
                              decode_s=round(time.monotonic() - t_decode, 4), exception=repr(e),
                              **_ticket_fields(ticket))
            return
        decode_s = round(time.monotonic() - t_decode, 4)
        if rec is not None:
            rec.update(_ticket_fields(ticket))
        if text:
            store_seq = None
            if session_id:
                store_seq = transcript_store.record_event(session_id, text)
            msg = final_message(text)
            if rec is not None:
                rec.update(decode_s=decode_s, text_empty=False, text_len=len(text),
                           text_words=len(text.split()), final_constructed=True, final_send_called=True)
            t_send = time.monotonic()
            try:
                await send(msg)
            except BaseException as e:
                await _finish(rec, "dropped_send_exception", early_return="send_exception",
                                  send_s=round(time.monotonic() - t_send, 4), exception=repr(e))
                raise
            await _finish(rec, "final_sent", send_s=round(time.monotonic() - t_send, 4))
            # Optional second pass (core/refiner.py): queued after the live final went out, never awaited here.
            if refiner is not None and store_seq is not None:
                refiner.submit(snapshot, text, make_refined_handler(store_seq, text), job_id=f"{session_id}:{store_seq}")
        else:
            await _finish(rec, "dropped_empty_text", early_return="empty_text", decode_s=decode_s,
                              text_empty=True, text_len=len(text) if text is not None else None,
                              text_words=0)

    partial_task = asyncio.create_task(partial_cycle())
    epoch = registry.speaker_connected(session_id, access_code)
    if billing is not None:
        billing.start_heartbeat()   # tells the API this session is alive even while the speaker is paused and sends no audio
    logger.info(f"Speaker connected (session={session_id})")
    try:
        async for message in websocket:
            if not isinstance(message, (bytes, bytearray)):
                continue
            if time.monotonic() - started_at > SESSION_MAX_DURATION_SECONDS:
                logger.info(f"Session {session_id} hit the max duration cap; ending it")
                await websocket.close(code=1000, reason="session time limit reached")
                break
            if billing is not None:
                n_samples = len(message) // BYTES_PER_SAMPLE
                fit_samples = billing.take(n_samples, SAMPLE_RATE)
                if fit_samples <= 0:
                    break
                if fit_samples < n_samples:
                    message = message[:fit_samples * BYTES_PER_SAMPLE]
            try:
                boundary = buffer.add_chunk(message)
            except Exception as e:
                # A malformed/corrupt audio frame (e.g. odd byte length
                # that doesn't divide evenly into 16-bit samples) must not
                # take the whole connection down -- drop the frame and
                # keep the session alive.
                logger.warning(f"dropped malformed audio frame: {e}")
                continue
            audio_bytes_received += len(message)
            if boundary:
                await flush(_flush_reason())
            if billing is not None and billing.exhausted:
                break
        if billing is not None and billing.exhausted:
            logger.info("session %s exhausted quota; closing", session_id)
            code, reason = close_params(billing)
            await websocket.close(code=code, reason=reason)
    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        partial_task.cancel()
        try:
            await partial_task
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.exception(f"partial task cleanup failed: {e}")
        try:
            await flush("disconnect")
        except Exception as e:
            logger.exception(f"final flush on disconnect failed: {e}")
        if billing is not None:
            try:
                # the closing report tells the API the session is over: let the last utterances reach the database first
                await mongo_mirror.drain()
            except Exception as e:
                logger.exception(f"mirror drain failed: {e}")
            try:
                await billing.finish()
            except Exception as e:
                logger.exception(f"final billing finish failed: {e}")
        await registry.speaker_disconnected(session_id, epoch)
        logger.info(f"Speaker disconnected (session={session_id})")
