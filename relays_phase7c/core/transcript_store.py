"""Tiny persistence layer for session transcripts -- SQLite, stdlib only.
Lets a viewer who joins mid-session see everything said so far (replayed
before live messages start arriving), and a viewer who opens the share
link after the session has ended still see the full transcript instead
of a dead connection.

Writes are one row per final utterance plus one row per session
start/end -- low enough volume that plain synchronous sqlite3 calls from
the async relay code are fine; not worth a thread pool for this.
"""
import os
import sqlite3
import time
from pathlib import Path

from . import mongo_mirror

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "transcripts.db"

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS sessions ("
    "session_id TEXT PRIMARY KEY, access_code TEXT, started_at REAL, ended_at REAL)",
    "CREATE TABLE IF NOT EXISTS transcript_events ("
    "session_id TEXT, seq INTEGER, text TEXT, created_at REAL)",
    # 2026-12-08 (docs/validation/UTTERANCE_RELIABILITY_DESIGN.md): a SEPARATE table, not a new column on
    # transcript_events -- an "unclear" event is never transcript text and must never be reachable through
    # get_history() (which backs transcript editing/export). seq is scoped to this table alone (its own
    # MAX(seq) per session_id, same pattern as transcript_events' seq), so it can never collide with or be
    # mistaken for a transcript line's seq.
    "CREATE TABLE IF NOT EXISTS unclear_events ("
    "session_id TEXT, seq INTEGER, reason TEXT, created_at REAL)",
)


def _ensure_global_order_column(conn: sqlite3.Connection) -> None:
    """2026-12-08 (owner-review follow-up on docs/validation/UTTERANCE_RELIABILITY_DESIGN.md): get_replay_events
    used to ORDER BY created_at alone. Verified directly that two rows sharing an identical created_at value
    (time.time() has finite resolution; a genuine tie is rare but was reproduced deliberately) replay in an
    unspecified order under SQLite's UNION ALL, not necessarily true insertion order. global_order is a single
    counter shared across BOTH tables, assigned at insert time, giving a correct, deterministic tiebreak
    regardless of timestamp resolution. Added via ALTER TABLE (idempotent, checked first) rather than changing
    _SCHEMA's CREATE TABLE text, since this file may run against a database created before this column existed.
    Existing transcript_events rows (if any) are backfilled from their own rowid, which already reflects their
    true relative insertion order within that table -- correct for this project's current, local-only, dev-only
    deployment, where unclear_events (introduced together with global_order) has no pre-existing rows to
    reconcile against."""
    for table in ("transcript_events", "unclear_events"):
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
        if "global_order" not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN global_order INTEGER")
    conn.execute("UPDATE transcript_events SET global_order = rowid WHERE global_order IS NULL")
    conn.commit()


def _new_connection(path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    for statement in _SCHEMA:
        conn.execute(statement)
    conn.commit()
    _ensure_global_order_column(conn)
    return conn


def _next_global_order(conn: sqlite3.Connection) -> int:
    """One counter shared across transcript_events and unclear_events -- see _ensure_global_order_column.
    Same MAX-then-insert idiom already used for every per-session seq in this file; synchronous, single
    connection, no concurrent writers (this module's own docstring already establishes that assumption)."""
    row = conn.execute(
        "SELECT COALESCE(MAX(x), -1) FROM ("
        "SELECT MAX(global_order) AS x FROM transcript_events "
        "UNION ALL SELECT MAX(global_order) AS x FROM unclear_events)"
    ).fetchone()
    return row[0] + 1


def _default_connection() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return _new_connection(DB_PATH)


_conn = _default_connection()


RESUME_WINDOW_S = float(os.environ.get("STT_RESUME_WINDOW_SECONDS", "300"))

# Sessions whose account was found to be deleting/deleted. Nothing is stored or mirrored for them any more.
_blocked: "dict[str, float]" = {}
_BLOCKED_MAX = 5000


def block_session(session_id: str) -> None:
    """The owning account is being deleted: purge this session's local rows and ignore every later write for it.
    (Only this session's rows; the relay holds nothing else for the account.)"""
    if not session_id:
        return
    _blocked[session_id] = time.time()
    while len(_blocked) > _BLOCKED_MAX:
        _blocked.pop(next(iter(_blocked)), None)
    try:
        _conn.execute("DELETE FROM transcript_events WHERE session_id = ?", (session_id,))
        _conn.execute("DELETE FROM unclear_events WHERE session_id = ?", (session_id,))
        _conn.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
        _conn.commit()
    except Exception:
        pass   # never raise into the audio path
    mongo_mirror.block_session(session_id)


def is_blocked(session_id) -> bool:
    """True once the owning account is known to be deleting/deleted, whether this module or the Mongo mirror found out.
    A block found only by the mirror is adopted here (local rows purged) the first time it is seen."""
    if session_id in _blocked:
        return True
    if mongo_mirror.is_blocked(session_id):
        block_session(session_id)
        return True
    return False


def start_session(session_id: str, access_code: str | None) -> None:
    if is_blocked(session_id):
        return
    prev = _conn.execute("SELECT ended_at FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
    # Same id seen again: a reconnect of the same speaker if the previous run is still open or ended
    # within RESUME_WINDOW_S -- keep its history (Phase 7E fix; before this every reconnect wiped it).
    resuming = prev is not None and (prev[0] is None or time.time() - prev[0] <= RESUME_WINDOW_S)
    _conn.execute(
        "INSERT INTO sessions (session_id, access_code, started_at, ended_at) VALUES (?, ?, ?, NULL) "
        "ON CONFLICT(session_id) DO UPDATE SET access_code = excluded.access_code, "
        "started_at = excluded.started_at, ended_at = NULL",
        (session_id, access_code, time.time()),
    )
    # An id reused after the resume window is a different run: start its history over.
    if not resuming:
        _conn.execute("DELETE FROM transcript_events WHERE session_id = ?", (session_id,))
        _conn.execute("DELETE FROM unclear_events WHERE session_id = ?", (session_id,))
    _conn.commit()
    mongo_mirror.start_session(session_id, access_code, reset=not resuming)


def end_session(session_id: str) -> None:
    if is_blocked(session_id):
        return
    _conn.execute("UPDATE sessions SET ended_at = ? WHERE session_id = ?", (time.time(), session_id))
    _conn.commit()
    mongo_mirror.end_session(session_id)


def record_event(session_id: str, text: str) -> int | None:
    if is_blocked(session_id):
        return None
    row = _conn.execute(
        "SELECT COALESCE(MAX(seq), -1) FROM transcript_events WHERE session_id = ?", (session_id,)
    ).fetchone()
    next_seq = row[0] + 1
    _conn.execute(
        "INSERT INTO transcript_events (session_id, seq, text, created_at, global_order) VALUES (?, ?, ?, ?, ?)",
        (session_id, next_seq, text, time.time(), _next_global_order(_conn)),
    )
    _conn.commit()
    mongo_mirror.record_event(session_id, next_seq, text)
    return next_seq


def update_event(session_id: str, seq: int, original: str, refined: str) -> bool:
    """Replace line `seq` with its refined text, only if it still holds `original` (a restarted session reuses seq numbers)."""
    if is_blocked(session_id):
        return False
    cur = _conn.execute(
        "UPDATE transcript_events SET text = ? WHERE session_id = ? AND seq = ? AND text = ?", (refined, session_id, seq, original)
    )
    _conn.commit()
    if cur.rowcount != 1:
        return False
    mongo_mirror.refine_event(session_id, seq, original, refined)
    return True


def get_session(session_id: str) -> dict | None:
    row = _conn.execute(
        "SELECT access_code, started_at, ended_at FROM sessions WHERE session_id = ?", (session_id,)
    ).fetchone()
    if row is None:
        return None
    return {"access_code": row[0], "started_at": row[1], "ended_at": row[2]}


def get_history(session_id: str) -> list[str]:
    rows = _conn.execute(
        "SELECT text FROM transcript_events WHERE session_id = ? ORDER BY seq", (session_id,)
    ).fetchall()
    return [r[0] for r in rows]


def record_unclear_event(session_id: str, reason: str) -> int | None:
    """Persists an "unclear" event (speech detected but not transcribed) so its seq survives a reconnect and
    the event itself can be replayed to a late-joining or reconnecting viewer (get_replay_events). seq is
    derived from THIS table's own MAX(seq) per session_id -- same pattern as record_event's store_seq, which
    is exactly why that one already survives reconnects and this one now does too. Never touches
    transcript_events, so get_history()'s contract (used by transcript editing/export) is completely
    unaffected -- an unclear event can never appear there.

    2026-12-08: also mirrored to MongoDB (reason code + seq only, no text, no audio) for the same durability
    transcript_events already has -- a lost local SQLite file no longer means lost gap history."""
    if is_blocked(session_id):
        return None
    row = _conn.execute(
        "SELECT COALESCE(MAX(seq), -1) FROM unclear_events WHERE session_id = ?", (session_id,)
    ).fetchone()
    next_seq = row[0] + 1
    _conn.execute(
        "INSERT INTO unclear_events (session_id, seq, reason, created_at, global_order) VALUES (?, ?, ?, ?, ?)",
        (session_id, next_seq, reason, time.time(), _next_global_order(_conn)),
    )
    _conn.commit()
    mongo_mirror.record_unclear_event(session_id, next_seq, reason)
    return next_seq


def get_replay_events(session_id: str) -> list[dict]:
    """Finals and unclear events, merged in true insertion order, for replaying to a (re)connecting or
    late-joining viewer -- an unclear gap replays in exactly the position it actually occurred, not bucketed
    before or after every final. Each item is {"kind": "final", "text": ...} or
    {"kind": "unclear", "seq": ..., "reason": ...}. Does not replace get_history() (unaffected, still used
    as-is for the transcript editing/export contract) -- this is additive, only consumed by replay call sites
    that also want to show unclear gaps.

    Ordered by global_order, not created_at -- created_at (time.time()) can tie between two rows (verified
    directly), and SQLite's UNION ALL does not fall back to insertion order on a tie. global_order is a single
    counter shared across both tables specifically to make this deterministic -- see
    _ensure_global_order_column."""
    rows = _conn.execute(
        "SELECT global_order, 'final' AS kind, text, NULL AS seq, NULL AS reason "
        "FROM transcript_events WHERE session_id = ? "
        "UNION ALL "
        "SELECT global_order, 'unclear' AS kind, NULL AS text, seq, reason "
        "FROM unclear_events WHERE session_id = ? "
        "ORDER BY global_order",
        (session_id, session_id),
    ).fetchall()
    out = []
    for global_order, kind, text, seq, reason in rows:
        if kind == "final":
            out.append({"kind": "final", "text": text})
        else:
            out.append({"kind": "unclear", "seq": seq, "reason": reason})
    return out
