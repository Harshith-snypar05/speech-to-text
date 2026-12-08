import core.transcript_store as transcript_store


def test_unknown_session_returns_none():
    assert transcript_store.get_session("never-started") is None
    assert transcript_store.get_history("never-started") == []


def test_start_session_then_record_events_then_end():
    transcript_store.start_session("sess1", access_code="abcd1234")
    transcript_store.record_event("sess1", "hello world")
    transcript_store.record_event("sess1", "second utterance")

    session = transcript_store.get_session("sess1")
    assert session is not None
    assert session["access_code"] == "abcd1234"
    assert session["ended_at"] is None
    assert transcript_store.get_history("sess1") == ["hello world", "second utterance"]

    transcript_store.end_session("sess1")
    assert transcript_store.get_session("sess1")["ended_at"] is not None
    # History survives past the end of the session.
    assert transcript_store.get_history("sess1") == ["hello world", "second utterance"]


def test_reconnect_with_same_session_id_keeps_history():
    transcript_store.start_session("reused", access_code=None)
    transcript_store.record_event("reused", "first run said this")
    transcript_store.end_session("reused")

    transcript_store.start_session("reused", access_code=None)   # reconnect within the resume window
    transcript_store.record_event("reused", "second run")
    assert transcript_store.get_history("reused") == ["first run said this", "second run"]
    assert transcript_store.get_session("reused")["ended_at"] is None


def test_same_session_id_after_resume_window_starts_over(monkeypatch):
    transcript_store.start_session("stale", access_code=None)
    transcript_store.record_event("stale", "old run")
    transcript_store.end_session("stale")
    monkeypatch.setattr(transcript_store, "RESUME_WINDOW_S", -1)
    transcript_store.start_session("stale", access_code=None)
    assert transcript_store.get_history("stale") == []


def test_events_ordered_by_insertion_not_text():
    transcript_store.start_session("ordered", access_code=None)
    for text in ["zebra", "apple", "mango"]:
        transcript_store.record_event("ordered", text)
    assert transcript_store.get_history("ordered") == ["zebra", "apple", "mango"]


# --- Unclear-event persistence (2026-12-08, docs/validation/UTTERANCE_RELIABILITY_DESIGN.md) -----------------

def test_record_unclear_event_seq_starts_at_zero_and_increments():
    transcript_store.start_session("unclear1", access_code=None)
    assert transcript_store.record_unclear_event("unclear1", "too_short") == 0
    assert transcript_store.record_unclear_event("unclear1", "too_quiet") == 1
    assert transcript_store.record_unclear_event("unclear1", "decode_failed") == 2


def test_unclear_seq_survives_across_separate_record_calls_same_session():
    # simulates a reconnect: a brand new "connection" (just a later call) continuing the SAME session_id must
    # not restart from 0 -- this is the exact collision the review found and this persistence fix closes.
    transcript_store.start_session("reconnectseq1", access_code=None)
    first = transcript_store.record_unclear_event("reconnectseq1", "too_short")
    # ... time passes, connection drops, a new one begins, same session_id ...
    second = transcript_store.record_unclear_event("reconnectseq1", "too_quiet")
    assert first == 0 and second == 1, "two different drops must never share a seq"


def test_unclear_seq_is_independent_per_session():
    transcript_store.start_session("unclear_a", access_code=None)
    transcript_store.start_session("unclear_b", access_code=None)
    assert transcript_store.record_unclear_event("unclear_a", "too_short") == 0
    assert transcript_store.record_unclear_event("unclear_b", "too_short") == 0
    assert transcript_store.record_unclear_event("unclear_a", "too_quiet") == 1


def test_unclear_events_never_appear_in_get_history():
    # get_history() backs transcript editing/export -- an unclear event must be structurally unable to leak in.
    transcript_store.start_session("noleak1", access_code=None)
    transcript_store.record_event("noleak1", "a real line")
    transcript_store.record_unclear_event("noleak1", "too_short")
    transcript_store.record_event("noleak1", "another real line")
    assert transcript_store.get_history("noleak1") == ["a real line", "another real line"]


def test_get_replay_events_merges_finals_and_unclear_in_chronological_order():
    transcript_store.start_session("replay1", access_code=None)
    transcript_store.record_event("replay1", "first final")
    transcript_store.record_unclear_event("replay1", "too_short")
    transcript_store.record_event("replay1", "second final")
    events = transcript_store.get_replay_events("replay1")
    assert events == [
        {"kind": "final", "text": "first final"},
        {"kind": "unclear", "seq": 0, "reason": "too_short"},
        {"kind": "final", "text": "second final"},
    ]


def test_get_replay_events_empty_for_unknown_session():
    assert transcript_store.get_replay_events("never-started-replay") == []


def test_block_session_purges_unclear_events_too():
    transcript_store.start_session("blockme1", access_code=None)
    transcript_store.record_unclear_event("blockme1", "too_short")
    transcript_store.block_session("blockme1")
    assert transcript_store.get_replay_events("blockme1") == []
    assert transcript_store.record_unclear_event("blockme1", "too_quiet") is None, "a blocked session must stay blocked"


def test_same_session_id_after_resume_window_starts_unclear_history_over_too(monkeypatch):
    transcript_store.start_session("staleunclear1", access_code=None)
    transcript_store.record_unclear_event("staleunclear1", "too_short")
    transcript_store.end_session("staleunclear1")
    monkeypatch.setattr(transcript_store, "RESUME_WINDOW_S", -1)
    transcript_store.start_session("staleunclear1", access_code=None)  # a genuinely new run, not a resume
    assert transcript_store.get_replay_events("staleunclear1") == []
    assert transcript_store.record_unclear_event("staleunclear1", "too_quiet") == 0, "old run's seq must not leak into the new one"


def test_reconnect_within_resume_window_keeps_unclear_history():
    transcript_store.start_session("resumeunclear1", access_code=None)
    transcript_store.record_unclear_event("resumeunclear1", "too_short")
    transcript_store.end_session("resumeunclear1")
    transcript_store.start_session("resumeunclear1", access_code=None)  # reconnect within the resume window
    assert transcript_store.get_replay_events("resumeunclear1") == [{"kind": "unclear", "seq": 0, "reason": "too_short"}]
    assert transcript_store.record_unclear_event("resumeunclear1", "too_quiet") == 1
