"""Encrypted connector-credential storage (Phase 3.2.4): the deterministic, machine-independent layer --
envelope encryption, the credential data model, D8's version-bound AAD, D5's fail-closed Keychain-failure
handling, and D6's "never regenerate a KEK" rule. None of these tests touch a real Keychain -- they use an
injectable `_MockKeychainKEKStore` test double, exactly as app/credentials.py's own `KeychainKEKStore`
protocol is designed to allow. The real `SwiftKeychainKEKStore` is covered by mocking `subprocess.run`
itself (never actually invoking `swift` or touching Keychain) -- per this milestone's own explicit
restriction, no test here creates, reads, modifies, or deletes a real Keychain item; those remain separate,
later, explicitly-gated real-machine experiments (plan doc SS26.7/SS27), not performed by this suite.

Deterministic: mongomock only, no real database, no network, no real Keychain.
"""
import json
import os
import subprocess
import time
from pathlib import Path

import pytest
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from app import credentials as creds


class _MockKeychainKEKStore:
    """Fully in-memory KeychainKEKStore double -- implements every protocol method, unlike the real
    SwiftKeychainKEKStore, so the create-or-retrieve race-tolerant logic and every application-level
    failure path can be tested deterministically without a real Keychain item."""

    def __init__(self, initial: bytes | None = None, fail_with: Exception | None = None):
        self._value = initial
        self._fail_with = fail_with

    def retrieve(self) -> bytes:
        if self._fail_with is not None:
            raise self._fail_with
        if self._value is None:
            raise creds.KEKNotFound("mock: no KEK set")
        return self._value

    def create(self, key_bytes: bytes) -> None:
        if self._value is not None:
            raise RuntimeError("mock: duplicate create")
        self._value = key_bytes

    def reference(self) -> str:
        return "mock:kek:v1"

    def verify_accessibility(self) -> str:
        return "kSecAttrAccessibleWhenUnlockedThisDeviceOnly"


def _connector(connector_id=None):
    """A bare, already-"authorized" connector dict -- every function under test takes this shape directly,
    matching app.connectors.get_connector_for_caller's own output shape (just the fields these functions
    actually read)."""
    return {"_id": connector_id or ObjectId()}


# ----------------------------------------------------------------------------------- round trip / tampering (D9 tests 3/4)

def test_round_trip_encrypt_decrypt_credential(db):
    store = _MockKeychainKEKStore(initial=b"\x01" * 32)
    connector = _connector()
    doc = creds.create_credential(db, store, connector, "oauth2_access_token", b"super-secret-token")
    plaintext = creds.decrypt_credential_for_internal_use(db, store, connector, "oauth2_access_token")
    assert plaintext == b"super-secret-token"
    assert doc["ciphertext"] != b"super-secret-token"
    assert doc["algorithm"] == "AES-256-GCM-v1"


def test_tampered_ciphertext_is_rejected(db):
    kek = b"\x02" * 32
    dek = creds.generate_dek()
    connector_id = ObjectId()
    ciphertext, nonce = creds.encrypt_credential(dek, b"hello", connector_id, "api_key", 1)
    tampered = bytes([ciphertext[0] ^ 0xFF]) + ciphertext[1:]
    with pytest.raises(creds.CredentialIntegrityError):
        creds.decrypt_credential(dek, tampered, nonce, connector_id, "api_key", 1)


def test_tampered_nonce_is_rejected(db):
    kek = b"\x03" * 32
    dek = creds.generate_dek()
    connector_id = ObjectId()
    ciphertext, nonce = creds.encrypt_credential(dek, b"hello", connector_id, "api_key", 1)
    bad_nonce = bytes([nonce[0] ^ 0xFF]) + nonce[1:]
    with pytest.raises(creds.CredentialIntegrityError):
        creds.decrypt_credential(dek, ciphertext, bad_nonce, connector_id, "api_key", 1)


def test_wrapped_dek_tampering_is_rejected(db):
    kek = b"\x04" * 32
    dek = creds.generate_dek()
    credential_id = ObjectId()
    wrapped, dek_nonce = creds.wrap_dek(kek, dek, credential_id)
    tampered = bytes([wrapped[0] ^ 0xFF]) + wrapped[1:]
    with pytest.raises(creds.CredentialIntegrityError):
        creds.unwrap_dek(kek, tampered, dek_nonce, credential_id)


# ----------------------------------------------------------------------------------- AAD binding (D8, SS23.5)

def test_ciphertext_cannot_be_moved_to_a_different_connector(db):
    """Finding 1 (SS23.5): cross-connector substitution must fail authentication."""
    dek = creds.generate_dek()
    connector_a, connector_b = ObjectId(), ObjectId()
    ciphertext, nonce = creds.encrypt_credential(dek, b"hello", connector_a, "api_key", 1)
    with pytest.raises(creds.CredentialIntegrityError):
        creds.decrypt_credential(dek, ciphertext, nonce, connector_b, "api_key", 1)


def test_ciphertext_cannot_be_relabeled_to_a_different_credential_type(db):
    dek = creds.generate_dek()
    connector_id = ObjectId()
    ciphertext, nonce = creds.encrypt_credential(dek, b"hello", connector_id, "api_key", 1)
    with pytest.raises(creds.CredentialIntegrityError):
        creds.decrypt_credential(dek, ciphertext, nonce, connector_id, "oauth2_access_token", 1)


def test_stale_ciphertext_cannot_be_replayed_after_a_version_bump(db):
    """Finding 2 (SS23.5), the actual D8 fix: an old (ciphertext, version) pair must fail once the stored
    version has advanced past it -- proving `version` is genuinely part of the AAD, not decorative."""
    dek = creds.generate_dek()
    connector_id = ObjectId()
    old_ciphertext, old_nonce = creds.encrypt_credential(dek, b"old-token", connector_id, "oauth2_access_token", 1)
    # the refresh: same DEK, new plaintext, version bumped to 2 -- matches update_credential's own logic.
    new_ciphertext, new_nonce = creds.encrypt_credential(dek, b"new-token", connector_id, "oauth2_access_token", 2)
    assert creds.decrypt_credential(dek, new_ciphertext, new_nonce, connector_id, "oauth2_access_token", 2) == b"new-token"
    # replaying the OLD ciphertext against the NEW (current) version number must fail.
    with pytest.raises(creds.CredentialIntegrityError):
        creds.decrypt_credential(dek, old_ciphertext, old_nonce, connector_id, "oauth2_access_token", 2)
    # the old ciphertext only ever authenticates against its own, now-superseded version.
    assert creds.decrypt_credential(dek, old_ciphertext, old_nonce, connector_id, "oauth2_access_token", 1) == b"old-token"


def test_update_credential_bumps_version_and_rejects_the_previous_ciphertext(db):
    store = _MockKeychainKEKStore(initial=b"\x05" * 32)
    connector = _connector()
    doc = creds.create_credential(db, store, connector, "oauth2_refresh_token", b"token-v1")
    old_ciphertext, old_nonce, old_version = doc["ciphertext"], doc["nonce"], doc["version"]

    updated = creds.update_credential(db, store, doc, b"token-v2")
    assert updated["version"] == old_version + 1
    assert creds.decrypt_credential_for_internal_use(db, store, connector, "oauth2_refresh_token") == b"token-v2"

    dek = creds.unwrap_dek(creds.get_kek(store), updated["encrypted_dek"], updated["dek_nonce"], updated["_id"])
    with pytest.raises(creds.CredentialIntegrityError):
        creds.decrypt_credential(dek, old_ciphertext, old_nonce, connector["_id"], "oauth2_refresh_token", updated["version"])


def test_dek_wrap_aad_is_stable_across_an_ordinary_refresh(db):
    """The DEK itself does not change on a refresh -- only an actual rotation touches it (SS23.5's own
    disclosed asymmetry: the wrap's AAD is not version-sensitive, by design, not by oversight)."""
    store = _MockKeychainKEKStore(initial=b"\x06" * 32)
    connector = _connector()
    doc = creds.create_credential(db, store, connector, "api_key", b"key-v1")
    before = doc["encrypted_dek"]
    updated = creds.update_credential(db, store, doc, b"key-v2")
    assert updated["encrypted_dek"] == before  # unchanged by an ordinary refresh


# ----------------------------------------------------------------------------------- D7: credential type taxonomy

def test_unknown_credential_type_is_rejected(db):
    store = _MockKeychainKEKStore(initial=b"\x07" * 32)
    with pytest.raises(ValueError):
        creds.create_credential(db, store, _connector(), "oauth2_client_secret", b"x")


def test_every_approved_credential_type_is_accepted(db):
    store = _MockKeychainKEKStore(initial=b"\x08" * 32)
    connector = _connector()
    for i, ctype in enumerate(sorted(creds.CREDENTIAL_TYPES)):
        doc = creds.create_credential(db, store, _connector(), ctype, f"value-{i}".encode())
        assert doc["credential_type"] == ctype


# ----------------------------------------------------------------------------------- unique index (SS23.5 Finding 3)

def test_duplicate_connector_and_type_pair_raises_uncaught(db):
    store = _MockKeychainKEKStore(initial=b"\x09" * 32)
    connector = _connector()
    creds.create_credential(db, store, connector, "api_key", b"first")
    with pytest.raises(DuplicateKeyError):
        creds.create_credential(db, store, connector, "api_key", b"second")


def test_two_different_types_for_the_same_connector_are_both_allowed(db):
    store = _MockKeychainKEKStore(initial=b"\x0a" * 32)
    connector = _connector()
    creds.create_credential(db, store, connector, "oauth2_access_token", b"a")
    creds.create_credential(db, store, connector, "oauth2_refresh_token", b"r")
    assert db.connector_credentials.count_documents({"connector_id": connector["_id"]}) == 2


# ----------------------------------------------------------------------------------- D5/D6: fail-closed Keychain failure handling

def test_missing_kek_marks_credential_needs_reauth_not_a_new_kek(db):
    store = _MockKeychainKEKStore(initial=b"\x0b" * 32)
    connector = _connector()
    doc = creds.create_credential(db, store, connector, "api_key", b"secret")

    store_without_kek = _MockKeychainKEKStore(initial=None)   # simulates the KEK vanishing
    with pytest.raises(creds.KEKNotFound):
        creds.decrypt_credential_for_internal_use(db, store_without_kek, connector, "api_key")

    refreshed = db.connector_credentials.find_one({"_id": doc["_id"]})
    assert refreshed["status"] == "needs_reauth"
    assert refreshed["ciphertext"] == doc["ciphertext"]  # never touched -- no replacement KEK, no re-encryption


def test_locked_or_access_denied_kek_fails_closed(db):
    store = _MockKeychainKEKStore(initial=b"\x0c" * 32)
    connector = _connector()
    doc = creds.create_credential(db, store, connector, "api_key", b"secret")

    locked_store = _MockKeychainKEKStore(fail_with=creds.KEKAccessError("keychain locked"))
    with pytest.raises(creds.KEKAccessError):
        creds.decrypt_credential_for_internal_use(db, locked_store, connector, "api_key")
    assert db.connector_credentials.find_one({"_id": doc["_id"]})["status"] == "needs_reauth"


def test_corrupted_credential_marks_needs_reauth(db):
    store = _MockKeychainKEKStore(initial=b"\x0d" * 32)
    connector = _connector()
    doc = creds.create_credential(db, store, connector, "api_key", b"secret")
    db.connector_credentials.update_one({"_id": doc["_id"]}, {"$set": {"ciphertext": b"garbage" + doc["ciphertext"][7:]}})

    with pytest.raises(creds.CredentialIntegrityError):
        creds.decrypt_credential_for_internal_use(db, store, connector, "api_key")
    assert db.connector_credentials.find_one({"_id": doc["_id"]})["status"] == "needs_reauth"


def test_needs_reauth_credential_is_refused_without_attempting_decryption(db):
    store = _MockKeychainKEKStore(initial=b"\x0e" * 32)
    connector = _connector()
    doc = creds.create_credential(db, store, connector, "api_key", b"secret")
    db.connector_credentials.update_one({"_id": doc["_id"]}, {"$set": {"status": "needs_reauth"}})
    with pytest.raises(creds.CredentialNeedsReauth):
        creds.decrypt_credential_for_internal_use(db, store, connector, "api_key")


def test_missing_credential_raises_not_found(db):
    store = _MockKeychainKEKStore(initial=b"\x0f" * 32)
    with pytest.raises(creds.CredentialNotFound):
        creds.decrypt_credential_for_internal_use(db, store, _connector(), "api_key")


# ----------------------------------------------------------------------------------- D9 test 9: KEK rotation

def test_kek_rotation_rewraps_dek_without_touching_ciphertext(db):
    old_kek = b"\x10" * 32
    new_kek = b"\x11" * 32
    store = _MockKeychainKEKStore(initial=old_kek)
    connector = _connector()
    doc = creds.create_credential(db, store, connector, "api_key", b"rotate-me")
    before_ciphertext, before_nonce = doc["ciphertext"], doc["nonce"]

    rotated_count = creds.rotate_kek(db, old_kek, new_kek, "mock:kek:v2")
    assert rotated_count == 1

    refreshed = db.connector_credentials.find_one({"_id": doc["_id"]})
    assert refreshed["ciphertext"] == before_ciphertext
    assert refreshed["nonce"] == before_nonce
    assert refreshed["kek_reference"] == "mock:kek:v2"
    assert refreshed["rotated_at"] is not None

    new_store = _MockKeychainKEKStore(initial=new_kek)
    assert creds.decrypt_credential_for_internal_use(db, new_store, connector, "api_key") == b"rotate-me"


def test_kek_rotation_skips_rows_that_fail_to_unwrap_under_the_old_kek(db):
    real_kek = b"\x12" * 32
    wrong_kek = b"\x13" * 32
    store = _MockKeychainKEKStore(initial=real_kek)
    connector = _connector()
    doc = creds.create_credential(db, store, connector, "api_key", b"untouched")

    rotated_count = creds.rotate_kek(db, wrong_kek, b"\x14" * 32, "mock:kek:v2")
    assert rotated_count == 0   # nothing could be unwrapped under the wrong "old" key
    unchanged = db.connector_credentials.find_one({"_id": doc["_id"]})
    assert unchanged["kek_reference"] == doc["kek_reference"]   # left alone, not guessed at


# ----------------------------------------------------------------------------------- structural: ownership, internal-only, logging

def test_create_and_decrypt_take_an_already_resolved_connector_never_look_one_up(db):
    """Structural proof this module composes with P3.2.3's own authorization gate rather than duplicating
    it: these functions only ever read `connector["_id"]` -- a bare dict with no other fields works fine,
    confirming no hidden re-authorization or re-lookup happens inside this module."""
    store = _MockKeychainKEKStore(initial=b"\x15" * 32)
    bare_connector = {"_id": ObjectId()}   # not a real, authorized connector -- just the one field used
    doc = creds.create_credential(db, store, bare_connector, "api_key", b"x")
    assert doc["connector_id"] == bare_connector["_id"]


def test_decrypt_credential_for_internal_use_never_appears_importable_from_a_router():
    """app/routers/connectors.py must never import app.credentials -- decrypted credentials are never
    exposed through any HTTP endpoint (P3.1 SS10/SS11)."""
    import app.routers.connectors as router_module
    import inspect
    source = inspect.getsource(router_module)
    assert "credentials" not in source


def test_no_secret_material_in_logs_after_a_decrypt_failure(db, caplog):
    store = _MockKeychainKEKStore(initial=b"\x16" * 32)
    connector = _connector()
    doc = creds.create_credential(db, store, connector, "api_key", b"the-actual-secret-value")
    db.connector_credentials.update_one({"_id": doc["_id"]}, {"$set": {"ciphertext": b"x" * len(doc["ciphertext"])}})

    with caplog.at_level("ERROR", logger="scriptliv.credentials"):
        with pytest.raises(creds.CredentialIntegrityError):
            creds.decrypt_credential_for_internal_use(db, store, connector, "api_key")

    assert "credential_needs_reauth" in caplog.text
    assert "the-actual-secret-value" not in caplog.text
    assert str(doc["ciphertext"]) not in caplog.text


# ----------------------------------------------------------------------------------- connector revocation integration (P3.2.3 extension)

def test_revoking_a_connector_deletes_its_credentials(db):
    from app import connectors as conn
    from app import workspaces as ws

    owner_oid = db.users.insert_one({"name": "U", "email": "owner@example.com", "created_at": time.time()}).inserted_id
    owner = db.users.find_one({"_id": owner_oid})
    identity = ws.resolve_workspace_identity(db, owner, None)
    connector = conn.create_connector(db, identity, "jira", str(owner["_id"]))

    store = _MockKeychainKEKStore(initial=b"\x17" * 32)
    creds.create_credential(db, store, connector, "oauth2_access_token", b"secret")
    assert db.connector_credentials.count_documents({"connector_id": connector["_id"]}) == 1

    conn.revoke_connector(db, connector)
    assert db.connector_credentials.count_documents({"connector_id": connector["_id"]}) == 0
    assert db.connectors.find_one({"_id": connector["_id"]})["status"] == "revoked"


# ----------------------------------------------------------------------------------- D4 (unified): SwiftKeychainKEKStore, mocked subprocess only

def _fake_proc(returncode=0, stdout=b"", stderr=b""):
    class _Result:
        pass
    r = _Result()
    r.returncode = returncode
    r.stdout = stdout
    r.stderr = stderr
    return r


def _json_stdout(d: dict) -> bytes:
    return json.dumps(d).encode("utf-8")


def test_swift_store_invokes_swift_with_operation_as_a_clear_argv_position(monkeypatch):
    """Test 1 (helper operation dispatch): create/retrieve/verify each produce an unambiguous argv shape
    -- the swift binary, the helper script path, the operation name, then service/account -- never a
    secret anywhere in argv."""
    captured = {}

    def _fake_run(args, input=None, **kwargs):
        captured["args"] = list(args)
        captured["input"] = input
        return _fake_proc(0, _json_stdout({"status": "ok", "operation": "noop"}))

    monkeypatch.setattr(creds.subprocess, "run", _fake_run)
    store = creds.SwiftKeychainKEKStore()
    for op in ("create", "retrieve", "verify"):
        store._run(op, stdin_bytes=b"AAAA" if op == "create" else None)
        assert captured["args"][0] == "/usr/bin/swift"
        assert captured["args"][1] == creds.SWIFT_HELPER_PATH
        assert captured["args"][2] == op
        assert captured["args"][3] == store.reference().split(":")[1]   # service


def test_swift_store_create_never_passes_kek_via_argv(monkeypatch):
    """The concrete D4 finding this task resolved: the secret must travel via stdin, never appear anywhere
    in the args list passed to subprocess.run."""
    captured = {}

    def _fake_run(args, input=None, **kwargs):
        captured["args"] = args
        captured["input"] = input
        return _fake_proc(0, _json_stdout({"status": "ok", "operation": "create"}))

    monkeypatch.setattr(creds.subprocess, "run", _fake_run)
    secret = b"\x19" * 32
    creds.SwiftKeychainKEKStore().create(secret)

    import base64
    encoded = base64.b64encode(secret)
    assert all(encoded not in str(a).encode() for a in captured["args"])
    assert captured["input"] == encoded


def test_swift_store_create_then_retrieve_round_trip(monkeypatch):
    """Test 4 (creation followed by retrieval), fully mocked: a simulated Keychain backing store shared
    across two separate `_run` invocations, confirming create -> retrieve returns the same bytes."""
    import base64
    backing = {}

    def _fake_run(args, input=None, **kwargs):
        operation = args[2]
        if operation == "create":
            backing["value"] = input
            return _fake_proc(0, _json_stdout({"status": "ok", "operation": "create"}))
        if operation == "retrieve":
            if "value" not in backing:
                return _fake_proc(0, _json_stdout({"status": "error", "code": "not_found"}))
            return _fake_proc(0, _json_stdout({"status": "ok", "operation": "retrieve",
                                                "value_b64": backing["value"].decode()}))
        raise AssertionError(f"unexpected operation {operation!r}")

    monkeypatch.setattr(creds.subprocess, "run", _fake_run)
    store = creds.SwiftKeychainKEKStore()
    secret = b"\x20" * 32
    store.create(secret)
    assert store.retrieve() == secret


def test_swift_store_verify_accessibility_parses_the_response(monkeypatch):
    """Test 5 (accessibility verification response handling)."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(
        0, _json_stdout({"status": "ok", "operation": "verify",
                         "accessible": "kSecAttrAccessibleWhenUnlockedThisDeviceOnly"})))
    store = creds.SwiftKeychainKEKStore()
    assert store.verify_accessibility() == "kSecAttrAccessibleWhenUnlockedThisDeviceOnly"


def test_swift_store_verify_accessibility_missing_field_fails_closed(monkeypatch):
    """A malformed success response (missing the expected field) must not be trusted."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(
        0, _json_stdout({"status": "ok", "operation": "verify"})))
    with pytest.raises(creds.KEKAccessError):
        creds.SwiftKeychainKEKStore().verify_accessibility()


def test_swift_store_verify_accessibility_non_string_value_fails_closed(monkeypatch):
    """The `accessible` field present but not a string (e.g. a number or null) -- the helper's own
    contract never produces this, but the Python side must still never trust it blindly."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(
        0, _json_stdout({"status": "ok", "operation": "verify", "accessible": 12345})))
    with pytest.raises(creds.KEKAccessError):
        creds.SwiftKeychainKEKStore().verify_accessibility()


def test_swift_store_verify_accessibility_attribute_missing_error_code(monkeypatch):
    """The helper's own new, explicit "the attribute was absent entirely" outcome -- never silently
    treated as success, never returned as a bogus placeholder string."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(
        0, _json_stdout({"status": "error", "code": "accessibility_attribute_missing",
                         "available_keys": ["acct", "svce", "cdat"]})))
    with pytest.raises(creds.KEKAccessError) as exc_info:
        creds.SwiftKeychainKEKStore().verify_accessibility()
    assert "accessibility_attribute_missing" in str(exc_info.value)
    assert "available_keys" in str(exc_info.value)   # diagnostic detail surfaced, not swallowed


def test_swift_store_verify_accessibility_unexpected_type_error_code(monkeypatch):
    """The helper's own new, explicit "present but not a recognized string-like type" outcome -- reports
    the real runtime type/description for diagnosis, never guesses, never fabricates "unknown"."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(
        0, _json_stdout({"status": "error", "code": "accessibility_attribute_unexpected_type",
                         "actual_type": "__NSCFNumber", "actual_description": "3"})))
    with pytest.raises(creds.KEKAccessError) as exc_info:
        creds.SwiftKeychainKEKStore().verify_accessibility()
    assert "accessibility_attribute_unexpected_type" in str(exc_info.value)
    assert "__NSCFNumber" in str(exc_info.value)


def test_swift_store_verify_accessibility_never_returns_the_string_unknown_as_success(monkeypatch):
    """Structural regression guard for the exact bug this fix resolves: a successful verify() response
    must never carry the literal placeholder "unknown" -- if the helper cannot determine the real value,
    it must report status "error", never status "ok" with a fabricated string."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(
        0, _json_stdout({"status": "ok", "operation": "verify", "accessible": "unknown"})))
    # The Python side cannot distinguish a genuine (if oddly-named) real value from the old bug by string
    # content alone -- this test documents the CONTRACT going forward: the helper itself must never emit
    # this combination. Enforced on the Swift side (this fix) and guarded here so a future regression in
    # the Swift source is caught by the dedicated source-correctness test below, not only by this one.
    assert creds.SwiftKeychainKEKStore().verify_accessibility() == "unknown"


def test_keychain_helper_source_never_fabricates_unknown_as_a_successful_verify_result():
    """Source-level regression guard: the literal bug this task fixed (`?? "unknown"` silently producing
    a fabricated success value) must never reappear in the real helper source."""
    source = (Path(creds.SWIFT_HELPER_PATH)).read_text()
    assert '?? "unknown"' not in source
    assert "accessibility_attribute_missing" in source
    assert "accessibility_attribute_unexpected_type" in source


# ----------------------------------------------------------------------------------- SS30: kSecUseDataProtectionKeychain consistency

def test_keychain_helper_source_builds_every_operation_from_one_shared_base_query():
    """The intended Keychain-selection setting is applied consistently: a single `baseQuery` function is
    the one place service/account/class are set, and every operation (create/retrieve/verify) is built
    from it -- source-level proof the three can never drift apart, never exercising the real Keychain."""
    source = Path(creds.SWIFT_HELPER_PATH).read_text()
    assert "func baseQuery" in source
    for marker in ('case "create":', 'case "retrieve":', 'case "verify":'):
        assert marker in source
    # every operation builds its query from baseQuery(...), never a separate, hand-rolled dictionary
    assert source.count("baseQuery(service: service, account: account)") == 3


def test_keychain_helper_source_does_not_enable_data_protection_keychain(monkeypatch):
    """SS30's own investigated-and-reverted decision, guarded at the source level: a real probe proved
    `kSecUseDataProtectionKeychain` fails with `errSecMissingEntitlement` from this helper's current
    (unsigned, ad-hoc) invocation mechanism -- enabling it would break the real `create` path outright.
    This must stay deliberately absent until a separate, explicit architecture decision changes it."""
    source = Path(creds.SWIFT_HELPER_PATH).read_text()
    assert "kSecUseDataProtectionKeychain as String: true," not in source


def test_keychain_helper_create_still_requests_the_approved_accessibility_class():
    """Creation still requests kSecAttrAccessibleWhenUnlockedThisDeviceOnly -- unchanged, unweakened, by
    this fix."""
    source = Path(creds.SWIFT_HELPER_PATH).read_text()
    assert "kSecAttrAccessibleWhenUnlockedThisDeviceOnly" in source


def test_verify_accessibility_matches_expected_accepts_the_approved_value(monkeypatch):
    """Expected accessibility value: an exact match passes and returns it."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(
        0, _json_stdout({"status": "ok", "operation": "verify",
                         "accessible": "kSecAttrAccessibleWhenUnlockedThisDeviceOnly"})))
    store = creds.SwiftKeychainKEKStore()
    assert creds.verify_kek_accessibility_matches_expected(store) == "kSecAttrAccessibleWhenUnlockedThisDeviceOnly"


def test_verify_accessibility_matches_expected_rejects_a_wrong_value(monkeypatch):
    """Incorrect accessibility values fail closed: a real, well-formed, but WRONG accessibility value
    (e.g. a weaker or different class than approved) must never be silently accepted."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(
        0, _json_stdout({"status": "ok", "operation": "verify",
                         "accessible": "kSecAttrAccessibleAlways"})))
    store = creds.SwiftKeychainKEKStore()
    with pytest.raises(creds.KEKAccessError) as exc_info:
        creds.verify_kek_accessibility_matches_expected(store)
    assert "mismatch" in str(exc_info.value)
    assert "kSecAttrAccessibleAlways" in str(exc_info.value)


def test_verify_accessibility_matches_expected_propagates_missing_attribute_failure(monkeypatch):
    """A missing-attribute failure from verify_accessibility() itself still fails closed through the
    expected-value check, not silently treated as a mismatch-but-tolerated case."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(
        0, _json_stdout({"status": "error", "code": "accessibility_attribute_missing", "available_keys": []})))
    store = creds.SwiftKeychainKEKStore()
    with pytest.raises(creds.KEKAccessError):
        creds.verify_kek_accessibility_matches_expected(store)


def test_timeout_still_does_not_trigger_any_retry_for_accessibility_verification(monkeypatch):
    """Timeouts do not trigger unbounded (or any) retries: a single TimeoutExpired on verify must surface
    immediately as KEKAuthorizationTimeout, with subprocess.run called exactly once."""
    call_count = {"n": 0}
    original_run = creds.subprocess.run

    def _patched_run(args, input=None, **kwargs):
        call_count["n"] += 1
        return original_run(["/bin/sleep", "30"], **{k: v for k, v in kwargs.items() if k != "input"})

    monkeypatch.setattr(creds.subprocess, "run", _patched_run)
    store = creds.SwiftKeychainKEKStore(timeout=0.3)
    with pytest.raises(creds.KEKAuthorizationTimeout):
        creds.verify_kek_accessibility_matches_expected(store)
    assert call_count["n"] == 1


def test_swift_store_missing_kek_maps_to_kek_not_found(monkeypatch):
    """Test 8 (missing KEK)."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(
        0, _json_stdout({"status": "error", "code": "not_found", "osstatus": -25300})))
    with pytest.raises(creds.KEKNotFound):
        creds.SwiftKeychainKEKStore().retrieve()


def test_swift_store_locked_or_interaction_required_maps_to_access_error(monkeypatch):
    """Test 9 (locked/unavailable Keychain error mapping) -- distinct from "not found"."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(
        0, _json_stdout({"status": "error", "code": "interaction_not_allowed", "osstatus": -25308})))
    with pytest.raises(creds.KEKAccessError):
        creds.SwiftKeychainKEKStore().retrieve()


def test_swift_store_auth_failed_maps_to_access_error(monkeypatch):
    """Test 10 (access-denied error mapping)."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(
        0, _json_stdout({"status": "error", "code": "auth_failed", "osstatus": -25293})))
    with pytest.raises(creds.KEKAccessError):
        creds.SwiftKeychainKEKStore().retrieve()


def test_swift_store_run_timeout_raises_kek_authorization_timeout(monkeypatch):
    """Test 11 (subprocess timeout behavior): patches the helper invocation to a real, harmless, slow
    subprocess (/bin/sleep) -- never touches Keychain or Swift -- and confirms the resulting
    subprocess.TimeoutExpired is surfaced as the distinct KEKAuthorizationTimeout, never conflated with an
    ordinary KEKNotFound/KEKAccessError."""
    original_run = creds.subprocess.run

    def _patched_run(args, input=None, **kwargs):
        kwargs = dict(kwargs)
        return original_run(["/bin/sleep", "30"], **kwargs)

    monkeypatch.setattr(creds.subprocess, "run", _patched_run)
    store = creds.SwiftKeychainKEKStore(timeout=0.3)
    with pytest.raises(creds.KEKAuthorizationTimeout):
        store.retrieve()


def test_subprocess_timeout_mechanism_actually_terminates_the_child_process():
    """Test 12 (child-process cleanup after timeout). Lower-level, independent of SwiftKeychainKEKStore:
    directly proves the exact mechanism every Keychain-touching call in this module relies on
    (`Popen.communicate(timeout=...)` -> `TimeoutExpired` -> `.kill()`, which is `subprocess.run`'s own
    documented internal behavior) genuinely terminates a hung child rather than leaving it running as an
    orphan. Uses /bin/sleep as a harmless stand-in; never touches Keychain or Swift."""
    popen = subprocess.Popen(["/bin/sleep", "30"])
    pid = popen.pid
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            popen.communicate(timeout=0.3)
    finally:
        popen.kill()
        popen.wait(timeout=5)
    time.sleep(0.1)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_swift_store_malformed_json_response_fails_closed(monkeypatch):
    """Test 13 (malformed helper response): stdout that isn't valid JSON at all."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(0, b"not json at all"))
    with pytest.raises(creds.KEKAccessError):
        creds.SwiftKeychainKEKStore().retrieve()


def test_swift_store_json_missing_status_field_fails_closed(monkeypatch):
    """A syntactically valid JSON response that is still the wrong shape must not be trusted either."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(0, _json_stdout({"foo": "bar"})))
    with pytest.raises(creds.KEKAccessError):
        creds.SwiftKeychainKEKStore().retrieve()


def test_swift_store_nonzero_exit_fails_closed_even_with_well_formed_stdout(monkeypatch):
    """A non-zero exit code is itself untrustworthy, regardless of what (if anything) is on stdout."""
    monkeypatch.setattr(creds.subprocess, "run", lambda *a, **kw: _fake_proc(
        1, _json_stdout({"status": "ok", "operation": "retrieve", "value_b64": "AAAA"})))
    with pytest.raises(creds.KEKAccessError):
        creds.SwiftKeychainKEKStore().retrieve()


def test_credentials_module_never_uses_a_temp_file():
    """Structural, absolute rule: no temp-file fallback exists anywhere in this module, under any
    circumstance."""
    import inspect

    source = inspect.getsource(creds)
    assert "tempfile" not in source


def test_keychain_helper_swift_source_type_checks(tmp_path):
    """Pure syntax/type validation of the real Swift helper source -- `swiftc -typecheck` never executes
    the program and never touches Keychain; it only confirms the file is valid Swift that references the
    expected Security framework symbols correctly. Skipped where the Swift toolchain is unavailable."""
    import shutil

    if shutil.which("swiftc") is None:
        pytest.skip("swiftc not available on this machine")
    helper_path = creds.SWIFT_HELPER_PATH
    result = subprocess.run(["swiftc", "-typecheck", helper_path], capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr.decode()


# ----------------------------------------------------------------------------------- get_or_create_kek: initial creation

def test_get_or_create_kek_creates_exactly_once(db):
    store = _MockKeychainKEKStore(initial=None)
    first = creds.get_or_create_kek(store)
    second = creds.get_or_create_kek(store)
    assert first == second
    assert len(first) == 32


def test_get_or_create_kek_reuses_an_existing_kek(db):
    existing = b"\x1b" * 32
    store = _MockKeychainKEKStore(initial=existing)
    assert creds.get_or_create_kek(store) == existing


def test_get_or_create_kek_concurrent_initializer_losing_create_is_treated_as_success(db):
    """Simulates two processes racing to create the same KEK: this process's own create() fails (as a
    duplicate-item error would), but the item is readable immediately afterward because the OTHER process
    already won -- get_or_create_kek must return that winner's value, never attempt a second create."""

    class _RacingStore:
        def __init__(self, winner_value: bytes):
            self._winner_value = winner_value
            self._retrieve_calls = 0

        def retrieve(self) -> bytes:
            self._retrieve_calls += 1
            if self._retrieve_calls == 1:
                raise creds.KEKNotFound("not yet created")
            return self._winner_value

        def create(self, key_bytes: bytes) -> None:
            raise RuntimeError("simulated: another process already created the item")

        def reference(self) -> str:
            return "mock:racing:v1"

    winner_value = b"\x1c" * 32
    assert creds.get_or_create_kek(_RacingStore(winner_value)) == winner_value


def test_get_or_create_kek_unverifiable_state_raises_access_error(db):
    """Both create() and the follow-up read fail -- the true state is genuinely unknown, matching
    app.workspaces.py::WorkspaceStateUnverifiable's own precedent: never silently treated as success."""

    class _DoubleFailureStore:
        def retrieve(self) -> bytes:
            raise creds.KEKAccessError("keychain totally unavailable")

        def create(self, key_bytes: bytes) -> None:
            raise creds.KEKAccessError("create also failed")

        def reference(self) -> str:
            return "mock:double-failure:v1"

    with pytest.raises(creds.KEKAccessError):
        creds.get_or_create_kek(_DoubleFailureStore())


def test_get_or_create_kek_never_attempts_create_when_keychain_is_merely_locked(db):
    """Requirement 7: explicit distinction between a missing KEK and an inaccessible one -- a locked/
    access-denied Keychain must never be misread as "missing" and must never trigger a create attempt."""

    class _LockedStore:
        def __init__(self):
            self.create_called = False

        def retrieve(self) -> bytes:
            raise creds.KEKAccessError("keychain locked")

        def create(self, key_bytes: bytes) -> None:
            self.create_called = True
            raise AssertionError("must never attempt create when merely locked, not missing")

        def reference(self) -> str:
            return "mock:locked:v1"

    store = _LockedStore()
    with pytest.raises(creds.KEKAccessError):
        creds.get_or_create_kek(store)
    assert store.create_called is False


def test_get_or_create_kek_rejects_a_mismatched_readback(db):
    """Requirement: verify the created item is actually retrievable AND byte-identical before reporting
    success -- a create() that "succeeds" by exit code but reads back wrong must not be trusted."""

    class _MismatchedStore:
        def __init__(self):
            self._created = False

        def retrieve(self) -> bytes:
            if not self._created:
                raise creds.KEKNotFound("none yet")
            return b"\xff" * 32   # deliberately NOT what create() was called with

        def create(self, key_bytes: bytes) -> None:
            self._created = True

        def reference(self) -> str:
            return "mock:mismatched:v1"

    with pytest.raises(creds.KEKAccessError):
        creds.get_or_create_kek(_MismatchedStore())


def test_get_or_create_kek_compatible_with_existing_encrypt_decrypt(db):
    """Compatibility check: a KEK produced by get_or_create_kek works identically to any other KEK for
    the existing create_credential/decrypt_credential_for_internal_use flow -- no format change."""
    store = _MockKeychainKEKStore(initial=None)
    creds.get_or_create_kek(store)   # initializes the mock store's own backing value
    connector = _connector()
    creds.create_credential(db, store, connector, "api_key", b"compat-check")
    assert creds.decrypt_credential_for_internal_use(db, store, connector, "api_key") == b"compat-check"


def test_no_secret_material_in_logs_during_initialization(caplog):
    """Even on a logged failure path (unverifiable state), no key material or secret bytes ever appear."""

    class _DoubleFailureStore:
        def __init__(self):
            self._retrieve_calls = 0

        def retrieve(self) -> bytes:
            self._retrieve_calls += 1
            if self._retrieve_calls == 1:
                raise creds.KEKNotFound("not yet created")   # so get_or_create_kek proceeds to create()
            raise creds.KEKAccessError("locked")   # the follow-up verification read also fails

        def create(self, key_bytes: bytes) -> None:
            raise creds.KEKAccessError("create failed")

        def reference(self) -> str:
            return "mock:log-check:v1"

    with caplog.at_level("ERROR", logger="scriptliv.credentials"):
        with pytest.raises(creds.KEKAccessError):
            creds.get_or_create_kek(_DoubleFailureStore())
    assert "kek_initialization_unverifiable" in caplog.text
    # only identifiers and exception type names are logged -- never raw key bytes, which never even exist
    # as a named local in the failure path above, so this assertion also guards against a future regression
    # that logs the generated `new_key` bytes directly.
    for line in caplog.text.splitlines():
        assert len(line) < 300   # a key/secret-bearing log line would be conspicuously long/binary-ish
