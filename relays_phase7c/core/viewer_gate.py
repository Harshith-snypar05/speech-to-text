"""Share-state gate for viewers. Active only when the relay runs against the ScriptLiv API (`billing.enabled()`).

Before this gate a viewer needed nothing but the session id (and an access code where the speaker had set one), so revoking a
share link or deleting a transcript in the app did not stop anyone who already knew the id from watching live or replaying the
saved transcript. Now the relay asks the API whether the session may be viewed: the session row must exist, the owner must
currently have a share link on it, and the owner's account must not be deleting or gone.

Share generation. The API also returns an opaque `generation` of the current share (a digest of the share token, which is
replaced on every re-share). A viewer is admitted under one generation and is dropped as soon as the current generation differs,
so revoking and then re-sharing does not let a viewer admitted under the old share carry on: they must reconnect and be
admitted again under the new one.

`check` returns `(viewable, generation)`. `viewable` is True, False, or None when the API could not be reached (`generation` is
then None). None is "not allowed" for a new viewer (fail closed) and tolerated for a short grace period for a viewer who is
already connected: a brief API outage must not disconnect every live viewer, and the cost of the grace is that revocation is
delayed by at most that long during an outage. Answers are cached for a few seconds and simultaneous checks for one session
share one API call, so a burst of viewers or a reconnect loop costs the API one call, not one per connection. A new viewer's
admission check skips the cache (`fresh=True`), so a revoke is honoured at once for anyone connecting.

Accepted revocation windows (the tests pin these): a new viewer is refused as soon as the API says so; a share revoked in the
few milliseconds between that check and the end of the history replay is caught by the first recheck; a connected viewer is
dropped within RECHECK_SECONDS + CACHE_SECONDS (15 s by default) of a revoke, delete, re-share or account deletion.

Without the API (staging without accounts) the gate is off and the old behaviour (session id + optional access code) applies.
That legacy path is NOT protected by this gate: there is no share state to check.
"""
import asyncio
import logging
import os
import time

from . import billing

logger = logging.getLogger(__name__)

CACHE_SECONDS = float(os.environ.get("SCRIPTLIV_VIEWER_CACHE_SECONDS", "5"))
RECHECK_SECONDS = float(os.environ.get("SCRIPTLIV_VIEWER_RECHECK_SECONDS", "10"))
UNVERIFIED_GRACE_SECONDS = billing.UNVERIFIED_GRACE_SECONDS
_CACHE_MAX = 2000

_cache: "dict[str, tuple[float, tuple]]" = {}   # session_id -> (monotonic time answered, (viewable, generation)); bounded
_inflight: "dict[str, asyncio.Future]" = {}      # session_id -> the API check currently running for it


def enabled() -> bool:
    return billing.enabled()


async def _ask(session_id: str) -> tuple:
    try:
        answer = await asyncio.to_thread(billing._post, "/internal/v1/sessions/viewable", {"session_id": session_id})
        result = (True, str(answer["generation"])) if answer.get("viewable") is True and answer.get("generation") else (False, None)
    except Exception as e:
        logger.warning("viewer gate: API check failed: %s", type(e).__name__)
        return (None, None)
    _cache.pop(session_id, None)
    _cache[session_id] = (time.monotonic(), result)
    while len(_cache) > _CACHE_MAX:
        _cache.pop(next(iter(_cache)), None)
    return result


async def check(session_id: str, fresh: bool = False) -> tuple:
    """(viewable, generation); see the module docstring. `fresh` ignores a cached answer."""
    hit = _cache.get(session_id)
    if not fresh and hit is not None and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    # Viewers who arrive together (a shared link opened by a room) share one API call instead of making one each.
    pending = _inflight.get(session_id)
    if pending is None:
        pending = _inflight[session_id] = asyncio.ensure_future(_ask(session_id))
        pending.add_done_callback(lambda _f, sid=session_id: _inflight.pop(sid, None))
    return await asyncio.shield(pending)
