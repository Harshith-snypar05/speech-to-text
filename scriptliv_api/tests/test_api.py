from app import usage

R = {"X-Relay-Secret": "test-relay-secret"}


def test_register_login_me_and_no_secrets_leak(client, user):
    r = client.get("/v1/me", headers=user["h"])
    assert r.status_code == 200 and "pwhash" not in r.text and "pwv" not in r.text
    assert client.post("/v1/auth/register", json={"name": "A", "email": "ANN@example.com", "password": "correct-horse-1"}).status_code == 409
    assert client.post("/v1/auth/login", json={"email": "ann@example.com", "password": "nope"}).status_code == 401
    assert client.post("/v1/auth/login", json={"email": "ann@example.com", "password": "correct-horse-1"}).status_code == 200


def test_requires_auth(client):
    for p in ("/v1/me", "/v1/usage", "/v1/sessions", "/v1/settings", "/v1/subscription"):
        assert client.get(p).status_code == 401


def test_weak_password_rejected(client):
    assert client.post("/v1/auth/register", json={"name": "A", "email": "b@example.com", "password": "short"}).status_code == 422


def test_email_verification_flow(client, unverified_user):
    user = unverified_user
    assert client.get("/v1/me", headers=user["h"]).json()["user"]["email_verified"] is False
    tok = user["verify"]["dev_token"]
    assert client.post("/v1/auth/verify-email", json={"token": tok}).status_code == 200
    assert client.get("/v1/me", headers=user["h"]).json()["user"]["email_verified"] is True
    assert client.post("/v1/auth/verify-email", json={"token": tok}).status_code == 400  # single use


def test_email_change_needs_password_then_verification(client, user):
    assert client.post("/v1/me/email", headers=user["h"], json={"new_email": "new@example.com", "password": "bad"}).status_code == 403
    r = client.post("/v1/me/email", headers=user["h"], json={"new_email": "new@example.com", "password": "correct-horse-1"})
    assert r.status_code == 200
    assert client.get("/v1/me", headers=user["h"]).json()["user"]["email"] == "ann@example.com"  # unchanged until verified
    client.post("/v1/auth/verify-email", json={"token": r.json()["dev_token"]})
    assert client.get("/v1/me", headers=user["h"]).json()["user"]["email"] == "new@example.com"


def test_email_change_unavailable_without_delivery(client, user, monkeypatch):
    monkeypatch.delenv("SCRIPTLIV_DEV_RETURN_TOKENS")
    r = client.post("/v1/me/email", headers=user["h"], json={"new_email": "n@example.com", "password": "correct-horse-1"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "email_not_configured"


def test_password_change_invalidates_old_tokens(client, user):
    r = client.post("/v1/me/password", headers=user["h"], json={"current_password": "correct-horse-1", "new_password": "another-pass-2"})
    assert r.status_code == 200
    assert client.get("/v1/me", headers=user["h"]).status_code == 401
    assert client.get("/v1/me", headers={"Authorization": "Bearer " + r.json()["token"]}).status_code == 200


def test_settings_roundtrip_and_validation(client, user):
    assert client.get("/v1/settings", headers=user["h"]).json()["settings"]["theme"] == "system"
    r = client.put("/v1/settings", headers=user["h"], json={"theme": "dark", "prevent_auto_lock": False, "personal_limit_minutes": 120})
    s = r.json()["settings"]
    assert s["theme"] == "dark" and s["prevent_auto_lock"] is False and s["personal_limit_minutes"] == 120
    assert client.put("/v1/settings", headers=user["h"], json={"theme": "neon"}).status_code == 422
    assert client.put("/v1/settings", headers=user["h"], json={"language": "xx"}).status_code == 422


def test_payments_never_simulated(client, user):
    assert client.get("/v1/plans").json()["purchasing_available"] is False
    r = client.post("/v1/billing/checkout", headers=user["h"], json={"kind": "pro"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "payments_not_configured"
    assert client.post("/v1/billing/webhook", content=b"{}", headers={"Stripe-Signature": "t=1,v1=bad"}).status_code == 400
    assert client.get("/v1/subscription", headers=user["h"]).json()["subscription"]["plan"] == "basic"


def test_cancel_basic_is_conflict(client, user):
    assert client.post("/v1/subscription/cancel", headers=user["h"]).status_code == 409


def test_internal_requires_relay_secret(client, user):
    assert client.post("/internal/v1/usage", json={"user_id": user["id"], "session_id": "sess-01", "cumulative_seconds": 5}).status_code == 403
    assert client.post("/internal/v1/usage", headers={"X-Relay-Secret": "wrong"}, json={}).status_code == 403


def test_relay_flow_meters_speaker_only_and_viewer_free(client, user):
    r = client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"}).json()
    assert r["allowed"] and r["user_id"] == user["id"]
    u = client.post("/internal/v1/usage", headers=R, json={"user_id": user["id"], "session_id": "sess-01", "cumulative_seconds": 90}).json()
    assert u["applied"]["applied_seconds"] == 90
    client.post("/internal/v1/usage", headers=R, json={"user_id": user["id"], "session_id": "sess-01", "cumulative_seconds": 90.4, "final": True})
    s = client.get("/v1/usage", headers=user["h"]).json()
    assert s["included_used_seconds"] == 91
    assert client.get("/v1/usage/sessions", headers=user["h"]).json()["sessions"][0]["metered_seconds"] == 91
    assert len(client.get("/v1/usage/sessions/sess-01/minutes", headers=user["h"]).json()["minutes"]) == 2
    assert client.get("/v1/sessions", headers=user["h"]).json()["sessions"][0]["ended_at"] is not None


def test_relay_start_rejects_bad_token_taken_session_and_exhausted(client, user, db):
    assert client.post("/internal/v1/sessions/start", headers=R, json={"token": "junk", "session_id": "sess-01"}).json()["reason"] == "invalid_token"
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    b = client.post("/v1/auth/register", json={"name": "Bo", "email": "bo@example.com", "password": "correct-horse-1"}).json()
    client.post("/v1/auth/verify-email", json={"token": b["verification"]["dev_token"]})
    b["token"] = client.post("/v1/auth/login", json={"email": "bo@example.com", "password": "correct-horse-1"}).json()["token"]
    assert client.post("/internal/v1/sessions/start", headers=R, json={"token": b["token"], "session_id": "sess-01"}).json()["reason"] == "session_taken"
    usage.record(db, user["id"], "sess-99", 300 * 60)
    r = client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-02"}).json()
    assert r["allowed"] is False and r["reason"] == "quota_exhausted"


def test_share_link_public_view_and_revoke(client, user, db):
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    db.transcript_events.insert_many([{"session_id": "sess-01", "seq": 2, "text": "world"}, {"session_id": "sess-01", "seq": 1, "text": "hello"}])
    assert client.get("/v1/shared/nope").status_code == 404
    sh = client.post("/v1/sessions/sess-01/share", headers=user["h"]).json()
    tok = sh["share_url"].rsplit("/", 1)[1]
    pub = client.get(f"/v1/shared/{tok}")  # no auth header
    assert pub.status_code == 200 and pub.json()["transcript"] == ["hello", "world"]
    assert pub.json()["app_links"]["deep_link"] == f"scriptliv://s/{tok}"
    assert user["id"] not in pub.text
    client.delete("/v1/sessions/sess-01/share", headers=user["h"])
    assert client.get(f"/v1/shared/{tok}").status_code == 404


def _ended_session_with_text(client, user, db, lines=("hello", "world", "again")):
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    db.transcript_events.insert_many([{"session_id": "sess-01", "seq": i, "text": t} for i, t in enumerate(lines)])
    client.post("/internal/v1/usage", headers=R, json={"user_id": user["id"], "session_id": "sess-01", "cumulative_seconds": 5, "final": True})


def test_edit_transcript_updates_text_and_shared_view_follows(client, user, db):
    _ended_session_with_text(client, user, db)
    tok = client.post("/v1/sessions/sess-01/share", headers=user["h"]).json()["share_url"].rsplit("/", 1)[1]
    r = client.put("/v1/sessions/sess-01/transcript", headers=user["h"], json={"lines": ["Hello,", " world ", "again"]})
    assert r.status_code == 200 and r.json()["transcript"] == ["Hello,", "world", "again"]
    assert client.get("/v1/sessions/sess-01", headers=user["h"]).json()["transcript"] == ["Hello,", "world", "again"]
    assert client.get(f"/v1/shared/{tok}").json()["transcript"] == ["Hello,", "world", "again"]
    assert r.json()["sharing"] is True   # editing never changes share state


def test_edit_transcript_blank_line_removes_it_and_extra_lines_append(client, user, db):
    _ended_session_with_text(client, user, db)
    r = client.put("/v1/sessions/sess-01/transcript", headers=user["h"], json={"lines": ["hello", "   ", "again"]})
    assert r.json()["transcript"] == ["hello", "again"]
    assert sorted(e["seq"] for e in db.transcript_events.find({"session_id": "sess-01"})) == [0, 1]
    r = client.put("/v1/sessions/sess-01/transcript", headers=user["h"], json={"lines": ["hello", "again", "new one"]})
    assert r.json()["transcript"] == ["hello", "again", "new one"]
    assert sorted(e["seq"] for e in db.transcript_events.find({"session_id": "sess-01"})) == [0, 1, 2]


def test_edit_transcript_refused_while_session_is_live(client, user, db):
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    db.transcript_events.insert_one({"session_id": "sess-01", "seq": 0, "text": "hello"})
    r = client.put("/v1/sessions/sess-01/transcript", headers=user["h"], json={"lines": ["changed"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "session_live"
    assert db.transcript_events.find_one({"session_id": "sess-01"})["text"] == "hello"


def test_edit_transcript_validation_and_ownership(client, user, db):
    _ended_session_with_text(client, user, db)
    url = "/v1/sessions/sess-01/transcript"
    assert client.put(url, headers=user["h"], json={"lines": ["  ", ""]}).status_code == 422          # would empty it
    assert client.put(url, headers=user["h"], json={"lines": ["x" * 4001]}).status_code == 422
    assert client.put(url, headers=user["h"], json={}).status_code == 422
    assert client.put(url, json={"lines": ["x"]}).status_code in (401, 403)
    b = client.post("/v1/auth/register", json={"name": "Bo", "email": "bo@example.com", "password": "correct-horse-1"}).json()
    client.post("/v1/auth/verify-email", json={"token": b["verification"]["dev_token"]})
    h = {"Authorization": "Bearer " + client.post("/v1/auth/login", json={"email": "bo@example.com", "password": "correct-horse-1"}).json()["token"]}
    assert client.put(url, headers=h, json={"lines": ["hijack"]}).status_code == 404
    assert client.get("/v1/sessions/sess-01", headers=user["h"]).json()["transcript"] == ["hello", "world", "again"]


def test_relay_refinement_cannot_overwrite_an_edit(client, user, db):
    """The relay refines with a filter on the original text; after an edit that filter no longer matches."""
    _ended_session_with_text(client, user, db)
    client.put("/v1/sessions/sess-01/transcript", headers=user["h"], json={"lines": ["Hello there", "world", "again"]})
    db.transcript_events.update_one({"session_id": "sess-01", "seq": 0, "text": "hello"}, {"$set": {"text": "refined"}})
    assert client.get("/v1/sessions/sess-01", headers=user["h"]).json()["transcript"][0] == "Hello there"


# --- session completion: every way a recording can end must leave a session that is ended, shared correctly and editable ---

def _usage(client, user, sid, secs, final=False):
    return client.post("/internal/v1/usage", headers=R, json={"user_id": user["id"], "session_id": sid, "cumulative_seconds": secs, "final": final})


def _age(db, sid, seconds):
    """Pretend the relay last reported `seconds` ago (the only clock the API has for a session whose relay vanished)."""
    import time
    t = time.time() - seconds
    db.sessions.update_one({"session_id": sid}, {"$set": {"started_at": t}})
    db.usage_sessions.update_one({"session_id": sid}, {"$set": {"last_report_at": t}})
    return t


def test_normal_stop_ends_the_session_once_and_a_duplicate_final_does_not_move_it(client, user, db):
    _ended_session_with_text(client, user, db)
    first = db.sessions.find_one({"session_id": "sess-01"})["ended_at"]
    assert first is not None
    import time
    time.sleep(0.01)
    assert _usage(client, user, "sess-01", 5, final=True).status_code == 200   # relay retried its closing report
    assert db.sessions.find_one({"session_id": "sess-01"})["ended_at"] == first
    assert client.put("/v1/sessions/sess-01/transcript", headers=user["h"], json={"lines": ["a", "b", "c"]}).status_code == 200


def test_relay_crash_leaves_no_closing_report_and_the_session_is_settled_as_ended(client, user, db):
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    db.transcript_events.insert_many([{"session_id": "sess-01", "seq": 0, "text": "hello"}, {"session_id": "sess-01", "seq": 1, "text": "world"}])
    _usage(client, user, "sess-01", 30)   # a live report, then the relay process is killed: no final report ever comes
    # still within the window: the session is live, editing is refused, and it is not yet touched
    assert client.put("/v1/sessions/sess-01/transcript", headers=user["h"], json={"lines": ["x"]}).status_code == 409
    assert client.get("/v1/sessions", headers=user["h"]).json()["sessions"][0]["ended_at"] is None
    last = _age(db, "sess-01", 600)
    s = client.get("/v1/sessions/sess-01", headers=user["h"]).json()
    assert s["ended_at"] == last and s["transcript"] == ["hello", "world"]          # ended at its last sign of life, text kept
    assert db.sessions.find_one({"session_id": "sess-01"})["ended_at"] == last      # persisted, not just displayed
    assert client.put("/v1/sessions/sess-01/transcript", headers=user["h"], json={"lines": ["Hello", "world"]}).json()["transcript"] == ["Hello", "world"]


def test_orphan_is_settled_in_the_list_and_on_the_public_share_page(client, user, db):
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    db.transcript_events.insert_one({"session_id": "sess-01", "seq": 0, "text": "hello"})
    tok = client.post("/v1/sessions/sess-01/share", headers=user["h"]).json()["share_url"].rsplit("/", 1)[1]
    assert client.get(f"/v1/shared/{tok}").json()["live"] is True
    _age(db, "sess-01", 600)
    assert client.get(f"/v1/shared/{tok}").json()["live"] is False
    assert client.get("/v1/sessions", headers=user["h"]).json()["sessions"][0]["ended_at"] is not None


def test_a_session_with_recent_reports_is_never_settled_as_ended(client, user, db):
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    _usage(client, user, "sess-01", 30)
    _age(db, "sess-01", 60)   # a quiet minute is not an orphan
    assert client.get("/v1/sessions/sess-01", headers=user["h"]).json()["ended_at"] is None
    assert client.put("/v1/sessions/sess-01/transcript", headers=user["h"], json={"lines": ["x"]}).status_code == 409


def test_live_report_reopens_a_session_that_was_only_inferred_ended(client, user, db):
    """A paused speaker goes quiet for minutes, is settled as ended, then resumes: the next report puts it back to live."""
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    _usage(client, user, "sess-01", 30)
    _age(db, "sess-01", 600)
    assert client.get("/v1/sessions/sess-01", headers=user["h"]).json()["ended_at"] is not None
    assert _usage(client, user, "sess-01", 60).status_code == 200
    assert client.get("/v1/sessions/sess-01", headers=user["h"]).json()["ended_at"] is None


def test_late_live_report_after_a_real_end_does_not_reopen_it(client, user, db):
    _ended_session_with_text(client, user, db)
    assert _usage(client, user, "sess-01", 5).status_code == 200   # a stray non-final report arriving after the final
    assert client.get("/v1/sessions/sess-01", headers=user["h"]).json()["ended_at"] is not None


def test_reconnect_reopens_the_session_and_a_second_stop_ends_it_again(client, user, db):
    _ended_session_with_text(client, user, db)
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})   # same id reconnects
    assert client.put("/v1/sessions/sess-01/transcript", headers=user["h"], json={"lines": ["x"]}).status_code == 409
    _usage(client, user, "sess-01", 12, final=True)
    assert client.get("/v1/sessions/sess-01", headers=user["h"]).json()["ended_at"] is not None


def test_settling_never_touches_another_users_session(client, user, db):
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    _age(db, "sess-01", 600)
    b = client.post("/v1/auth/register", json={"name": "Bo", "email": "bo@example.com", "password": "correct-horse-1"}).json()
    client.post("/v1/auth/verify-email", json={"token": b["verification"]["dev_token"]})
    h = {"Authorization": "Bearer " + client.post("/v1/auth/login", json={"email": "bo@example.com", "password": "correct-horse-1"}).json()["token"]}
    assert client.get("/v1/sessions/sess-01", headers=h).status_code == 404
    assert db.sessions.find_one({"session_id": "sess-01"})["ended_at"] is None   # a stranger's request settles nothing


# --- 2.1: a paused recording is not an abandoned one, and a superseded speaker cannot end its replacement ---

def _start(client, user, sid="sess-01"):
    r = client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": sid})
    assert r.status_code == 200 and r.json()["allowed"]
    return r.json()


def _report(client, user, sid, secs, generation, final=False):
    body = {"user_id": user["id"], "session_id": sid, "cumulative_seconds": secs, "final": final}
    if generation is not None:
        body["generation"] = generation
    r = client.post("/internal/v1/usage", headers=R, json=body)
    assert r.status_code == 200
    return r.json()


def test_start_mints_a_new_generation_for_every_connection(client, user, db):
    a = _start(client, user)["generation"]
    b = _start(client, user)["generation"]
    assert a and b and a != b
    assert db.sessions.find_one({"session_id": "sess-01"})["generation"] == b


def test_paused_session_that_keeps_heartbeating_is_never_settled_or_editable(client, user, db):
    g = _start(client, user)["generation"]
    _report(client, user, "sess-01", 5, g)
    _age(db, "sess-01", 600)   # the speaker paused ten minutes ago: no audio, so no audio-driven reports since
    _report(client, user, "sess-01", 5, g)   # relay heartbeat: same cumulative seconds, not final
    assert client.get("/v1/sessions/sess-01", headers=user["h"]).json()["ended_at"] is None
    assert client.put("/v1/sessions/sess-01/transcript", headers=user["h"], json={"lines": ["x"]}).status_code == 409
    assert [x["ended_at"] for x in client.get("/v1/sessions", headers=user["h"]).json()["sessions"]] == [None]


def test_heartbeat_bills_nothing(client, user, db):
    g = _start(client, user)["generation"]
    _report(client, user, "sess-01", 7, g)
    before = db.usage_sessions.find_one({"session_id": "sess-01"})["metered_seconds"]
    for _ in range(3):
        _report(client, user, "sess-01", 7, g)
    assert db.usage_sessions.find_one({"session_id": "sess-01"})["metered_seconds"] == before


def test_session_with_no_heartbeat_and_no_reports_is_still_settled_after_a_crash(client, user, db):
    g = _start(client, user)["generation"]
    t = _age(db, "sess-01", 600)
    s = client.get("/v1/sessions/sess-01", headers=user["h"]).json()
    assert s["ended_at"] == t   # crash recovery is unchanged: ended at its last sign of life


def test_a_delayed_final_from_the_old_speaker_does_not_end_the_new_session(client, user, db):
    old = _start(client, user)["generation"]
    _report(client, user, "sess-01", 5, old)
    new = _start(client, user)["generation"]   # the user reconnected; the old speaker is still shutting down
    r = _report(client, user, "sess-01", 9, old, final=True)   # its closing report arrives late
    assert r["stale"] is True
    assert db.sessions.find_one({"session_id": "sess-01"})["ended_at"] is None
    assert db.usage_sessions.find_one({"session_id": "sess-01"})["ended_at"] is None
    assert client.put("/v1/sessions/sess-01/transcript", headers=user["h"], json={"lines": ["x"]}).status_code == 409
    nxt = _report(client, user, "sess-01", 10, new)   # the new speaker carries on and is not told the session ended
    assert nxt["allowed"] is True and "stale" not in nxt


def test_a_stale_final_still_bills_the_audio_it_carried(client, user, db):
    old = _start(client, user)["generation"]
    _start(client, user)
    _report(client, user, "sess-01", 9, old, final=True)
    assert db.usage_sessions.find_one({"session_id": "sess-01"})["metered_seconds"] >= 9


def test_a_stale_live_report_neither_reopens_nor_extends_nor_is_allowed_to_continue(client, user, db):
    old = _start(client, user)["generation"]
    new = _start(client, user)["generation"]
    _report(client, user, "sess-01", 4, new, final=True)   # the current speaker really stopped
    ended = db.sessions.find_one({"session_id": "sess-01"})["ended_at"]
    assert ended is not None
    r = _report(client, user, "sess-01", 6, old)   # a leftover report from the superseded connection
    assert r["allowed"] is False and r["reason"] == "superseded" and r["stale"] is True
    assert db.sessions.find_one({"session_id": "sess-01"})["ended_at"] == ended   # not reopened


def test_the_current_speakers_final_ends_the_session_first_wins(client, user, db):
    old = _start(client, user)["generation"]
    new = _start(client, user)["generation"]
    _report(client, user, "sess-01", 5, new, final=True)
    first = db.sessions.find_one({"session_id": "sess-01"})["ended_at"]
    assert first is not None
    _report(client, user, "sess-01", 5, new, final=True)   # retry
    _report(client, user, "sess-01", 8, old, final=True)   # late stale final
    assert db.sessions.find_one({"session_id": "sess-01"})["ended_at"] == first


def test_reports_without_a_generation_are_treated_as_current(client, user, db):
    _start(client, user)
    _report(client, user, "sess-01", 5, None, final=True)   # an older relay that does not send one
    assert db.sessions.find_one({"session_id": "sess-01"})["ended_at"] is not None


def test_a_wrong_generation_cannot_end_a_session_it_does_not_own(client, user, db):
    _start(client, user)
    r = _report(client, user, "sess-01", 5, "not-a-real-generation", final=True)
    assert r["stale"] is True
    assert db.sessions.find_one({"session_id": "sess-01"})["ended_at"] is None


def _gate(client, sid):
    r = client.post("/internal/v1/sessions/viewable", headers=R, json={"session_id": sid})
    assert r.status_code == 200
    return r.json()


def _viewable(client, sid):
    return _gate(client, sid)["viewable"]


def test_relay_viewer_gate_generation_changes_on_every_reshare_and_never_leaks_the_token(client, user, db):
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    tok1 = client.post("/v1/sessions/sess-01/share", headers=user["h"]).json()["share_url"].rsplit("/", 1)[1]
    g1 = _gate(client, "sess-01")
    assert g1["viewable"] is True and g1["generation"] and tok1 not in str(g1)
    assert _gate(client, "sess-01")["generation"] == g1["generation"]                           # stable while the share stands
    assert client.post("/v1/sessions/sess-01/share", headers=user["h"]).status_code == 200      # sharing again keeps the token
    assert _gate(client, "sess-01")["generation"] == g1["generation"]
    client.delete("/v1/sessions/sess-01/share", headers=user["h"])
    assert _gate(client, "sess-01") == {"viewable": False, "generation": None}
    client.post("/v1/sessions/sess-01/share", headers=user["h"])                                # revoke, then share again
    g2 = _gate(client, "sess-01")
    assert g2["viewable"] is True and g2["generation"] != g1["generation"]                      # a viewer admitted under g1 is not valid


def test_relay_viewer_gate_database_error_is_an_error_never_an_allow(db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    c = TestClient(app, raise_server_exceptions=False)

    def boom(*a, **k):
        raise RuntimeError("database down")

    monkeypatch.setattr(type(db.sessions), "find_one", boom)
    r = c.post("/internal/v1/sessions/viewable", headers=R, json={"session_id": "sess-01"})
    assert r.status_code == 500 and "viewable" not in r.text


def test_relay_viewer_gate_follows_share_state_and_deletion(client, user, db):
    """The relay asks this before admitting (and while keeping) a viewer, so each way of withdrawing a recording must flip it."""
    assert client.post("/internal/v1/sessions/viewable", json={"session_id": "sess-01"}).status_code in (401, 403)   # relay secret required
    assert _viewable(client, "sess-01") is False                                                 # unknown session
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    assert _viewable(client, "sess-01") is False                                                 # recorded but never shared
    client.post("/v1/sessions/sess-01/share", headers=user["h"])
    assert _viewable(client, "sess-01") is True
    client.delete("/v1/sessions/sess-01/share", headers=user["h"])
    assert _viewable(client, "sess-01") is False                                                 # share revoked
    client.post("/v1/sessions/sess-01/share", headers=user["h"])
    assert _viewable(client, "sess-01") is True
    assert client.delete("/v1/sessions/sess-01", headers=user["h"]).status_code == 204
    assert _viewable(client, "sess-01") is False                                                 # transcript deleted


def test_relay_viewer_gate_refuses_a_tombstoned_owner(client, user, db):
    from bson import ObjectId
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    client.post("/v1/sessions/sess-01/share", headers=user["h"])
    assert _viewable(client, "sess-01") is True
    db.users.update_one({"_id": ObjectId(user["id"])}, {"$set": {"deleting": True}})
    assert _viewable(client, "sess-01") is False
    db.users.delete_one({"_id": ObjectId(user["id"])})                                           # account gone, session row left behind
    assert _viewable(client, "sess-01") is False


def test_cannot_touch_other_users_sessions(client, user):
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    b = client.post("/v1/auth/register", json={"name": "Bo", "email": "bo@example.com", "password": "correct-horse-1"}).json()
    client.post("/v1/auth/verify-email", json={"token": b["verification"]["dev_token"]})
    h = {"Authorization": "Bearer " + client.post("/v1/auth/login", json={"email": "bo@example.com", "password": "correct-horse-1"}).json()["token"]}
    assert client.get("/v1/sessions/sess-01", headers=h).status_code == 404
    assert client.post("/v1/sessions/sess-01/share", headers=h).status_code == 404
    assert client.delete("/v1/sessions/sess-01", headers=h).status_code == 404
    assert client.get("/v1/sessions", headers=h).json()["sessions"] == []


def test_delete_session_keeps_usage_history(client, user):
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    client.post("/internal/v1/usage", headers=R, json={"user_id": user["id"], "session_id": "sess-01", "cumulative_seconds": 60})
    assert client.delete("/v1/sessions/sess-01", headers=user["h"]).status_code == 204
    assert client.get("/v1/usage", headers=user["h"]).json()["included_used_seconds"] == 60


def test_delete_session_cascades_phase2_data_but_spares_a_sibling_session(client, user, db):
    """Deleting a session must also remove its Phase 2 artifacts/qa_turns/feedback (DEF-01) -- but a sibling
    session's own Phase 2 data, deleted or not, must never be touched."""
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-01"})
    client.post("/internal/v1/sessions/start", headers=R, json={"token": user["token"], "session_id": "sess-02"})
    for sid in ("sess-01", "sess-02"):
        db.artifacts.insert_one({"session_id": sid, "owner_id": user["id"], "type": "executive_summary", "versions": []})
        db.qa_turns.insert_one({"session_id": sid, "owner_id": user["id"], "question": "q", "answer": "", "answered": False})
        db.feedback.insert_one({"session_id": sid, "owner_id": user["id"], "artifact_type": "executive_summary",
                                "version": 1, "category": "useful"})

    assert client.delete("/v1/sessions/sess-01", headers=user["h"]).status_code == 204

    assert db.artifacts.count_documents({"session_id": "sess-01"}) == 0
    assert db.qa_turns.count_documents({"session_id": "sess-01"}) == 0
    assert db.feedback.count_documents({"session_id": "sess-01"}) == 0
    assert db.artifacts.count_documents({"session_id": "sess-02"}) == 1
    assert db.qa_turns.count_documents({"session_id": "sess-02"}) == 1
    assert db.feedback.count_documents({"session_id": "sess-02"}) == 1


# --- verified email is required for transcription, share links and purchases (unverified may still sign in and read) ---

def test_unverified_can_sign_in_view_profile_and_request_another_email(client, unverified_user):
    h = unverified_user["h"]
    assert client.get("/v1/me", headers=h).status_code == 200
    assert client.get("/v1/subscription", headers=h).status_code == 200
    assert client.get("/v1/usage", headers=h).status_code == 200
    assert client.post("/v1/me/email/resend", headers=h).status_code == 200


def test_unverified_blocked_from_transcription_sharing_and_purchase(client, unverified_user, db):
    u = unverified_user
    r = client.post("/internal/v1/sessions/start", headers=R, json={"token": u["token"], "session_id": "sess-01"}).json()
    assert r["allowed"] is False and r["reason"] == "email_not_verified"
    assert db.sessions.count_documents({}) == 0 and db.usage_sessions.count_documents({}) == 0   # nothing created or reserved
    db.sessions.insert_one({"session_id": "sess-02", "owner_id": u["id"], "created_at": 1, "started_at": 1, "ended_at": None})
    s = client.post("/v1/sessions/sess-02/share", headers=u["h"])
    assert s.status_code == 403 and s.json()["error"]["code"] == "email_not_verified"
    c = client.post("/v1/billing/checkout", headers=u["h"], json={"kind": "pro"})
    assert c.status_code == 403 and c.json()["error"]["code"] == "email_not_verified"


def test_verifying_unblocks_transcription(client, unverified_user):
    u = unverified_user
    client.post("/v1/auth/verify-email", json={"token": u["verify"]["dev_token"]})
    r = client.post("/internal/v1/sessions/start", headers=R, json={"token": u["token"], "session_id": "sess-01"}).json()
    assert r["allowed"] is True


def test_delete_account_needs_password_and_removes_data(client, user, db):
    h = user["h"]
    r = client.request("DELETE", "/v1/me", json={"password": "wrong"}, headers=h)
    assert r.status_code == 403
    assert client.request("DELETE", "/v1/me", json={"password": "correct-horse-1"}, headers=h).json() == {"deleted": True}
    assert client.get("/v1/me", headers=h).status_code == 401
    assert client.post("/v1/auth/login", json={"email": "ann@example.com", "password": "correct-horse-1"}).status_code == 401
    assert db.users.count_documents({}) == 0


def test_delete_account_blocked_while_paid_plan_active(client, user, db):
    client.get("/v1/subscription", headers=user["h"])  # creates the subscription doc
    db.subscriptions.update_one({"user_id": user["id"]}, {"$set": {"plan": "pro", "cancel_at_period_end": False}})
    r = client.request("DELETE", "/v1/me", json={"password": "correct-horse-1"}, headers=user["h"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "active_subscription"
    db.subscriptions.update_one({"user_id": user["id"]}, {"$set": {"cancel_at_period_end": True}})
    assert client.request("DELETE", "/v1/me", json={"password": "correct-horse-1"}, headers=user["h"]).status_code == 200


def test_feedback_is_stored(client, user, db):
    r = client.post("/v1/feedback", json={"kind": "feature", "title": "Dark mode", "message": "please"}, headers=user["h"])
    assert r.status_code == 201
    assert db.feedback.find_one({"title": "Dark mode"})["email"] == "ann@example.com"
    assert client.post("/v1/feedback", json={"title": "x"}).status_code == 401
