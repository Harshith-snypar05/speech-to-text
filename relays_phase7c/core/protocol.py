"""Wire-format message builders and connection-param parsing, matching
what the Flutter clients speak (see
st_transcribe_app/lib/services/live_transcript_parser.dart).
"""
import re
from urllib.parse import parse_qs, urlsplit

_SESSION_ID_RE = re.compile(r'^[A-Za-z0-9_-]{6,64}$')
_ACCESS_CODE_RE = re.compile(r'^[A-Za-z0-9]{4,32}$')
_VALID_ROLES = {"speaker", "viewer"}


def partial_message(text: str) -> dict:
    return {"text": text, "partial": True}


def final_message(text: str) -> dict:
    return {"text": text, "partial": False}


def refine_message(seq: int, original: str, refined: str) -> dict:
    """Replace an already-sent final. Deliberately has no "text" key: clients that predate it ignore the message instead
    of showing it as a new line. `original` identifies the line, so clients need not count finals (joins, reconnects)."""
    return {"type": "refine", "seq": seq, "original": original, "refined": refined}


_VALID_UNCLEAR_REASONS = {"too_short", "too_quiet", "decode_failed", "timeout", "connection"}


def unclear_message(seq: int, reason: str) -> dict:
    """Speech was detected but could not be transcribed (docs/validation/UTTERANCE_RELIABILITY_DESIGN.md).
    Deliberately has no "text" key, matching refine_message's own convention -- a client that predates this
    message type safely ignores it (falls through to the text/partial branch, finds no "text", returns) rather
    than crashing or misrendering it as transcript content. `seq` is the same per-session flush-attempt counter
    already used for diagnostics (never reused across flush attempts), so a reconnecting client can recognize a
    repeat the same way it already must for finals. `reason` is a closed set so the client never has to parse
    or guess at internal failure-mode strings."""
    if reason not in _VALID_UNCLEAR_REASONS:
        raise ValueError(f"unclear_message: unknown reason {reason!r}, expected one of {sorted(_VALID_UNCLEAR_REASONS)}")
    return {"type": "unclear", "seq": seq, "reason": reason}


def ended_message() -> dict:
    return {"type": "ended"}


def is_valid_session_id(session_id: str | None) -> bool:
    return bool(session_id) and bool(_SESSION_ID_RE.match(session_id))


def is_valid_access_code(code: str | None) -> bool:
    """None (no code supplied) is valid -- code is optional. A supplied
    code must still match the expected shape."""
    return code is None or bool(_ACCESS_CODE_RE.match(code))


class ConnectionParams:
    __slots__ = ("role", "session_id", "access_code", "token")

    def __init__(self, role: str, session_id: str | None, access_code: str | None, token: str | None = None):
        self.role = role
        self.session_id = session_id
        self.access_code = access_code
        self.token = token


def parse_connection_params(websocket) -> ConnectionParams:
    query = urlsplit(websocket.request.path).query
    params = parse_qs(query)
    role = (params.get("role", ["speaker"])[0]).strip().lower()
    if role not in _VALID_ROLES:
        role = "speaker"
    session_id = params.get("session", [None])[0]
    access_code = params.get("code", [None])[0]
    return ConnectionParams(role, session_id, access_code, params.get("token", [None])[0])
