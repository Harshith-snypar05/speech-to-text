"""Session/broadcast lifecycle shared by all three relays: a speaker
connects with ?role=speaker&session=<token>, a viewer connects with
?role=viewer&session=<token> and receives the same transcript messages
read-only. Live broadcast ends the moment the speaker disconnects, but
the transcript itself (see transcript_store) outlives that -- a viewer
opening the link later, during or after the session, still gets it.
"""
import asyncio
import json
import logging
import time

import websockets

from . import transcript_store, viewer_gate
from .protocol import ended_message, final_message, is_valid_session_id, unclear_message

logger = logging.getLogger(__name__)

# Close codes in the 4000-4999 private-use range (the websockets library
# and browsers treat these as ordinary application closes, not protocol
# errors) so the client can tell these apart if it ever wants to.
CLOSE_INVALID_SESSION = 4400
CLOSE_UNAUTHORIZED = 4401
CLOSE_FORBIDDEN = 4403
CLOSE_AT_CAPACITY = 4429
CLOSE_TRY_AGAIN_LATER = 1013   # standard code: the share state could not be checked right now; a client may retry


class SessionRegistry:
    """One instance per relay process. Tracks which session_ids have
    viewers (`sessions`), which have a currently-connected speaker
    (`active_speakers`) -- the latter is what lets viewer cleanup tell
    "no speaker ever showed up for this id" (safe to drop the empty
    entry) apart from "speaker is live with zero viewers right now"
    (must not drop it) -- and an optional per-session access code set by
    whoever is currently speaking.
    """

    def __init__(self, max_viewers_per_session: int = 50, max_total_connections: int = 200):
        self.sessions: dict[str, set] = {}
        self.active_speakers: set[str] = set()
        self.access_codes: dict[str, str] = {}
        self._speaker_epoch: dict[str, int] = {}   # session_id -> the newest speaker connection's number
        self.max_viewers_per_session = max_viewers_per_session
        self.max_total_connections = max_total_connections
        self._total_connections = 0

    async def broadcast(self, session_id: str, payload: dict):
        viewers = self.sessions.get(session_id)
        if not viewers:
            return
        dead = []
        message = json.dumps(payload)
        for viewer in viewers:
            try:
                await viewer.send(message)
            except Exception:
                dead.append(viewer)
        for viewer in dead:
            viewers.discard(viewer)

    async def handle_viewer(self, websocket, session_id: str | None, access_code: str | None = None):
        if not is_valid_session_id(session_id):
            await websocket.close(code=CLOSE_INVALID_SESSION, reason="missing or malformed session id")
            return
        generation = None
        if viewer_gate.enabled():
            # With accounts, a viewer is admitted only while the owner shares the session (see core/viewer_gate.py), and stays
            # bound to the share generation they were admitted under. This runs before anything is replayed, so a revoked or
            # deleted session shows nothing, live or saved. A new viewer's check skips the cache so a revoke counts at once.
            viewable, generation = await viewer_gate.check(session_id, fresh=True)
            if viewable is not True:
                if viewable is False:
                    await websocket.close(code=CLOSE_UNAUTHORIZED, reason="session is not shared")
                else:
                    await websocket.close(code=CLOSE_TRY_AGAIN_LATER, reason="sharing status unavailable")
                return
        persisted = transcript_store.get_session(session_id)
        # The in-memory code (live session) wins if present; otherwise fall
        # back to the persisted one so a code-protected session still
        # requires it after the speaker has disconnected.
        required_code = self.access_codes.get(session_id) or (persisted["access_code"] if persisted else None)
        if required_code and access_code != required_code:
            await websocket.close(code=CLOSE_UNAUTHORIZED, reason="invalid or missing access code")
            return
        if self._total_connections >= self.max_total_connections:
            await websocket.close(code=CLOSE_AT_CAPACITY, reason="server at capacity")
            return

        # 2026-12-08 (docs/validation/UTTERANCE_RELIABILITY_DESIGN.md): replays finals AND unclear events in
        # chronological order, so a late-joining or reconnecting viewer sees a gap that happened before they
        # arrived, not a transcript that silently looks complete. get_history() itself is untouched -- still
        # used as-is for the transcript editing/export contract; this is a separate, additive read.
        events = transcript_store.get_replay_events(session_id) if persisted else []
        try:
            for ev in events:
                if ev["kind"] == "final":
                    await websocket.send(json.dumps(final_message(ev["text"])))
                else:
                    await websocket.send(json.dumps(unclear_message(ev["seq"], ev["reason"])))
        except websockets.exceptions.ConnectionClosed:
            return

        already_ended = persisted is not None and persisted["ended_at"] is not None and session_id not in self.active_speakers
        if already_ended:
            try:
                await websocket.send(json.dumps(ended_message()))
            except websockets.exceptions.ConnectionClosed:
                pass
            await websocket.close(code=1000, reason="session ended")
            logger.info(f"Viewer opened ended session {session_id}, replayed {len(events)} saved message(s)")
            return

        viewers = self.sessions.setdefault(session_id, set())
        if len(viewers) >= self.max_viewers_per_session:
            await websocket.close(code=CLOSE_AT_CAPACITY, reason="session viewer limit reached")
            return
        viewers.add(websocket)
        self._total_connections += 1
        logger.info(f"Viewer joined session {session_id} ({len(viewers)}/{self.max_viewers_per_session})")
        watcher = asyncio.create_task(self._watch_share(websocket, session_id, generation)) if viewer_gate.enabled() else None
        try:
            async for _ in websocket:
                pass  # viewers don't send anything; just hold the connection open
        except websockets.exceptions.ConnectionClosed:
            pass
        finally:
            if watcher is not None:
                watcher.cancel()
            viewers.discard(websocket)
            self._total_connections -= 1
            if not viewers and session_id not in self.active_speakers:
                self.sessions.pop(session_id, None)
                self.access_codes.pop(session_id, None)
            logger.info(f"Viewer left session {session_id}")

    async def _watch_share(self, websocket, session_id: str, admitted_generation: str):
        """Closes this viewer once the owner stops sharing the session, deletes it, deletes the account, or replaces the share
        they were admitted under (revoke then re-share: the viewer must reconnect and be admitted again). If the API cannot be
        reached the viewer is kept for UNVERIFIED_GRACE_SECONDS (a short outage must not drop everyone), then closed."""
        unknown_since = None
        while True:
            await asyncio.sleep(viewer_gate.RECHECK_SECONDS)
            try:
                viewable, generation = await viewer_gate.check(session_id)
            except Exception:
                # Never let a bug here leave a viewer connected and unwatched: treat it as "could not verify".
                logger.exception("viewer gate: unexpected error while rechecking %s", session_id)
                viewable, generation = None, None
            if viewable is True and generation == admitted_generation:
                unknown_since = None
                continue
            if viewable is None:
                unknown_since = unknown_since if unknown_since is not None else time.monotonic()
                if time.monotonic() - unknown_since < viewer_gate.UNVERIFIED_GRACE_SECONDS:
                    continue
                code, reason = CLOSE_TRY_AGAIN_LATER, "sharing status unavailable"
            else:
                code, reason = CLOSE_UNAUTHORIZED, "session is not shared"
            logger.info(f"Closing viewer of session {session_id}: {reason}")
            try:
                await websocket.close(code=code, reason=reason)
            except Exception:
                pass
            return

    def speaker_connected(self, session_id: str | None, access_code: str | None = None) -> int:
        """Register a speaker connection and return its epoch. A later connection for the same session gets a higher one."""
        if session_id:
            self._speaker_epoch[session_id] = epoch = self._speaker_epoch.get(session_id, 0) + 1
            self.active_speakers.add(session_id)
            if access_code:
                self.access_codes[session_id] = access_code
            else:
                self.access_codes.pop(session_id, None)
            transcript_store.start_session(session_id, access_code)
            return epoch
        return 0

    async def speaker_disconnected(self, session_id: str | None, epoch: int | None = None):
        """End the session for viewers. A connection that has been superseded (its epoch is no longer the newest) is gone
        but must not end the session its replacement is now serving."""
        if not session_id:
            return
        if epoch is not None and self._speaker_epoch.get(session_id) != epoch:
            logger.info("superseded speaker for %s disconnected; session continues with its replacement", session_id)
            return
        self.active_speakers.discard(session_id)
        self.access_codes.pop(session_id, None)
        transcript_store.end_session(session_id)
        await self.broadcast(session_id, ended_message())
        # list(...) snapshots the set -- closing each viewer triggers their
        # own handler's finally block, which discards them from this same
        # set concurrently; iterating the live set directly raises
        # "Set changed size during iteration".
        for viewer in list(self.sessions.pop(session_id, ())):
            try:
                await viewer.close(code=1000, reason="session ended")
            except Exception:
                pass
