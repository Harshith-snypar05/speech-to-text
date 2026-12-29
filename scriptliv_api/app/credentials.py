"""Encrypted connector-credential storage (Phase 3.2.4): envelope encryption for OAuth tokens/API keys,
built on top of the already-accepted P3.2.3 connector foundation (`app/connectors.py`) -- not reopened or
redesigned here, only extended at its one documented hook (`revoke_connector`, see that function's own
module for the call site this adds).

Owner-approved decisions this module implements (docs/phase3_workflow_integrations/phase3_2_implementation_
plan.md SS22/SS23, ALL OWNER APPROVED 2026-12-14):

  D1  The KEK is a macOS Keychain generic-password item (`kSecClassGenericPassword`), not a `SecKey`.
      AES-256-GCM itself runs in this process, via `cryptography`'s `AESGCM` -- not inside the Security
      framework.
  D2  Keychain accessibility class: `kSecAttrAccessibleWhenUnlockedThisDeviceOnly` (SS23.2's refinement,
      superseding SS22's original `AfterFirstUnlock` pick) -- matches today's fully-interactive operating
      model; a stricter-than-necessary choice is never a correctness problem, only a future migration if an
      unattended mode is ever separately authorized.
  D3  No background service exists or is created by this module. The API stays interactive.
  D4  **Unified native implementation (2026-12-16, plan doc SS27, OWNER APPROVED).** A real experiment
      (SS26.7) proved that creating a Keychain item via one process (a Swift helper calling `SecItemAdd`)
      and reading it back via a DIFFERENT process (`/usr/bin/security`) triggers an interactive
      authorization request that HANGS indefinitely in a non-interactive context, rather than failing
      cleanly -- Keychain's default access-control model trusts only the creating process by default.
      **Every KEK operation -- create, retrieve, AND verify -- now goes through the SAME Swift helper
      script (`app/keychain_helper.swift`), invoked via subprocess, never mixed with the CLI.** The helper
      explicitly sets `kSecAttrAccessibleWhenUnlockedThisDeviceOnly` on every create (the approved D2
      value, finally enforceable -- the basic `security` CLI could never set this attribute at all).
      **Investigated 2026-12-15 (plan doc SS30): `kSecUseDataProtectionKeychain` was tried and reverted.**
      A real probe found `kSecAttrAccessible` absent entirely from the returned attributes without it;
      Apple's own TN3137 technical note confirms this attribute requires the data protection keychain.
      **A second real probe then proved this flag cannot be used from this helper's current invocation
      mechanism**: `SecItemAdd` failed immediately with `errSecMissingEntitlement` (-34018) -- the data
      protection keychain requires real code-signing entitlements a bare, ad-hoc-signed `swift
      <script>.swift` process does not have. Enabling it would make the real `create` path fail outright,
      strictly worse than the unenforced-but-working accessibility this helper has today. **Not enabled.**
      Resolving this requires its own, separately-authorized architecture decision (code-signing/
      provisioning the helper, or an equivalent), not a code tweak -- see SS30 for the full record.
      `app/keychain_helper.swift::baseQuery` remains the one shared place every operation builds its query
      from, so whatever IS common to all three can never drift apart.
      Communication: argv for non-sensitive identifiers only, stdin for the one sensitive value (the KEK,
      base64-encoded, `create` only), one line of JSON on stdout for every outcome (success or error),
      never the secret in an error path. **Every subprocess call has its own explicit, bounded timeout**
      (added specifically because the real experiment demonstrated an unbounded hang is a genuine failure
      mode, not a theoretical one) -- a timeout raises `KEKAuthorizationTimeout`, distinct from a clean
      `KEKNotFound`/`KEKAccessError`, since a hang is a materially different, more concerning signal
      (likely an access-control/identity mismatch) than an ordinary, fast failure. `_MockKeychainKEKStore`
      (tests only) implements every operation fully, in memory, for every application-logic test that does
      not require a real Keychain -- none of which this module's own tests exercise against one.
  D5  No request-triggered retry on a Keychain failure. Never a replacement KEK generated when encrypted
      credentials already exist -- the one absolute, non-negotiable rule this entire module exists to
      protect (P3.1 SS11, SS21.1, unchanged).
  D6  No plaintext KEK export, anywhere, ever. Losing the KEK means every affected credential needs
      reauthorization -- `needs_reauth`, never a guess, never a silent new KEK.
  D7  `CREDENTIAL_TYPES` is a fixed, closed set: `oauth2_access_token`, `oauth2_refresh_token`, `api_key`.
      No platform-level OAuth client secret belongs here (that stays in `config.py`'s existing env-var
      pattern, unchanged -- SS22-D7's own reasoning).
  D8  AAD binds the credential ciphertext to `connector_id` + `credential_type` + `version` (SS23.5's fix:
      `version` was added specifically so a stale ciphertext from before a refresh can never be replayed as
      current) and binds the wrapped DEK to the credential document's own `_id`. A unique index on
      `(connector_id, credential_type)` (db.py::ensure_indexes) makes that AAD context actually unique, not
      merely assumed to be (SS23.5 Finding 3).

D3 (workspace deletion, unrelated numbering to D3 above) remains BLOCKED on P3.1 SS17 item 7, untouched.
D9's real-machine experiments (SS22) are NOT performed by this module and are not satisfied by it existing
-- they remain a separate, later, physically-disruptive validation step.
"""
from __future__ import annotations

import base64
import json
import logging
import secrets
import subprocess
import time
from pathlib import Path
from typing import Protocol

from bson import ObjectId
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

log = logging.getLogger("scriptliv.credentials")

ALGORITHM = "AES-256-GCM-v1"
SCHEMA_VERSION = 1
# D7 (OWNER APPROVED 2026-12-14): closed set. A platform-level OAuth client secret is never a row here --
# see this module's own top docstring.
CREDENTIAL_TYPES = frozenset({"oauth2_access_token", "oauth2_refresh_token", "api_key"})

KEK_SERVICE = "com.snypar.scriptliv.connector-kek"
KEK_ACCOUNT = "scriptliv-api"
SWIFT_HELPER_PATH = str(Path(__file__).parent / "keychain_helper.swift")
# SS27.5 (OWNER APPROVED 2026-12-16): mandatory on every single Keychain-touching subprocess call, added
# specifically because a real experiment demonstrated an unbounded hang (a stuck authorization request) is
# a genuine failure mode, not a theoretical one -- never optional, never a request-triggered retry target.
KEK_SUBPROCESS_TIMEOUT_SECONDS = 5
# D5 (OWNER APPROVED 2026-12-14): background-health-check retry parameters only -- never a request-time
# retry. Mirrors account_deletion.py's own existing BACKOFF_BASE_SECONDS constant, not a new number
# invented from nothing.
KEK_RETRY_ATTEMPTS = 3
KEK_RETRY_BACKOFF_BASE_SECONDS = 30


class KEKNotFound(Exception):
    """The KEK Keychain item does not exist. D6: never answered by generating a replacement -- every
    credential wrapped under the missing KEK must be treated as needing reauthorization."""


class KEKAccessError(Exception):
    """The KEK exists but could not be read right now (locked Keychain, permission denied, or any other
    Keychain-level failure distinct from "not found") -- a different root cause than KEKNotFound, same
    safe outcome: fail closed, never fall back to anything insecure, never retry blindly on a
    request-triggered call (D5)."""


class KEKAuthorizationTimeout(Exception):
    """Raised when a Keychain-touching subprocess call did not complete within its own bounded timeout.
    Confirmed real, not theoretical (SS26.7/SS27 of the plan doc): an authorization request the Security
    framework cannot display or that nothing can answer in a non-interactive context does not fail fast on
    its own -- it hangs. Every call in this module has its own explicit timeout specifically because of
    this observed behavior; the child process is always terminated (`subprocess.run`'s own `timeout=`
    guarantees this -- no orphaned child process survives a timeout). Deliberately distinct from
    `KEKNotFound`/`KEKAccessError`: a timeout is a materially different, more concerning operational signal
    (most likely an access-control/identity mismatch) than an ordinary, fast failure, and is never silently
    folded into either."""


class CredentialIntegrityError(Exception):
    """Raised when AES-GCM authentication fails -- a tampered or corrupted ciphertext, a mismatched AAD
    (wrong connector/type/version), or a wrapped DEK that no longer unwraps under the current KEK. Mapped
    directly from `cryptography.exceptions.InvalidTag`; never logged with ciphertext or key bytes."""


class CredentialNotFound(Exception):
    """No `connector_credentials` document exists for the requested (connector, credential_type) pair."""


class CredentialNeedsReauth(Exception):
    """The credential exists but its own `status` is not `"active"` -- raised instead of returning stale or
    unusable plaintext."""


class KeychainKEKStore(Protocol):
    """The one interface every KEK-backed operation in this module depends on -- real callers use
    `SwiftKeychainKEKStore`; tests use an injectable, fully in-memory double. Nothing in this module ever
    talks to Keychain directly outside an implementation of this protocol."""

    def retrieve(self) -> bytes: ...
    def create(self, key_bytes: bytes) -> None: ...
    def reference(self) -> str: ...
    def verify_accessibility(self) -> str: ...


class SwiftKeychainKEKStore:
    """D4 (OWNER APPROVED 2026-12-16, plan doc SS27, "unified native Swift Keychain implementation"): the
    real, Keychain-backed store. Every operation -- `create`, `retrieve`, `verify_accessibility` -- goes
    through the SAME Swift helper script (`app/keychain_helper.swift`), invoked via subprocess, never
    mixed with `/usr/bin/security` or any other identity. This specifically avoids the cross-identity ACL
    mismatch a real experiment (SS26.7) proved causes an indefinite hang: Keychain's default
    access-control model trusts only the creating process to read an item without an interactive prompt;
    this class never crosses that boundary.

    Communication with the helper: argv carries only non-sensitive identifiers (operation name, service,
    account); stdin carries the one sensitive value (`create`'s secret, base64-encoded); stdout is exactly
    one line of JSON for every outcome, success or error (`{"status": "ok", ...}` /
    `{"status": "error", "code": ..., "osstatus": ...}`). A non-zero exit code, or stdout that fails to
    parse as that shape, is a malformed response -- never assumed successful, never partially trusted
    (this task's own explicit requirement). Every call has its own explicit, bounded timeout
    (`KEK_SUBPROCESS_TIMEOUT_SECONDS`) -- `subprocess.run`'s own `timeout=` guarantees the child process is
    terminated, never left running, on expiry; a timeout raises `KEKAuthorizationTimeout`, distinct from a
    clean `KEKNotFound`/`KEKAccessError`.
    """

    def __init__(self, service: str = KEK_SERVICE, account: str = KEK_ACCOUNT,
                 helper_path: str = SWIFT_HELPER_PATH, timeout: float = KEK_SUBPROCESS_TIMEOUT_SECONDS):
        self._service = service
        self._account = account
        self._helper_path = helper_path
        self._timeout = timeout

    def reference(self) -> str:
        return f"keychain:{self._service}:{self._account}:v1"

    def _run(self, operation: str, stdin_bytes: bytes | None = None) -> dict:
        """The one place every helper invocation happens. Never logs stdin, stdout, or stderr content --
        only the operation name, which carries no secret."""
        try:
            proc = subprocess.run(
                ["/usr/bin/swift", self._helper_path, operation, self._service, self._account],
                input=stdin_bytes, capture_output=True, timeout=self._timeout, check=False)
        except subprocess.TimeoutExpired as e:
            log.error("kek_helper_timeout operation=%s reference=%s", operation, self.reference())
            raise KEKAuthorizationTimeout(
                f"Keychain helper did not respond within {self._timeout}s for operation={operation!r} -- "
                f"the child process has been terminated") from e
        except OSError as e:
            raise KEKAccessError(f"Keychain helper invocation failed: {type(e).__name__}") from e
        if proc.returncode != 0:
            raise KEKAccessError(f"Keychain helper exited {proc.returncode} for operation={operation!r}")
        try:
            response = json.loads(proc.stdout.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as e:
            raise KEKAccessError(f"Keychain helper produced an unparseable response: {type(e).__name__}") from e
        if not isinstance(response, dict) or "status" not in response:
            raise KEKAccessError("Keychain helper response was not the expected shape -- refusing to trust it")
        return response

    def _raise_for_error(self, response: dict) -> None:
        code = response.get("code", "unknown")
        if code == "not_found":
            raise KEKNotFound(f"no KEK item for service={self._service!r} account={self._account!r}")
        # Diagnostic-only fields the helper may attach for accessibility-extraction failures specifically
        # (SS28/verify-extraction fix) -- never secret-bearing: attribute NAMES/TYPES, never any value
        # tied to the credential/KEK itself (verify's own query never requests kSecReturnData at all).
        detail = {k: response[k] for k in ("available_keys", "actual_type", "actual_description") if k in response}
        raise KEKAccessError(
            f"Keychain helper reported {code!r} (osstatus={response.get('osstatus')!r}"
            + (f", detail={detail}" if detail else "") + ")")

    def retrieve(self) -> bytes:
        response = self._run("retrieve")
        if response.get("status") == "error":
            self._raise_for_error(response)
        value_b64 = response.get("value_b64")
        if not isinstance(value_b64, str):
            raise KEKAccessError("Keychain helper's retrieve response had no value_b64 field")
        try:
            return base64.b64decode(value_b64)
        except Exception as e:
            raise KEKAccessError(f"Keychain helper's value_b64 was not valid base64: {type(e).__name__}") from e

    def create(self, key_bytes: bytes) -> None:
        encoded = base64.b64encode(key_bytes)
        response = self._run("create", stdin_bytes=encoded)
        if response.get("status") == "error":
            self._raise_for_error(response)

    def verify_accessibility(self) -> str:
        """Returns the real, stored `kSecAttrAccessible` value -- diagnostic/test use only, never part of
        the normal credential read/write path. Raises the same error types as `retrieve()`/`create()`."""
        response = self._run("verify")
        if response.get("status") == "error":
            self._raise_for_error(response)
        accessible = response.get("accessible")
        if not isinstance(accessible, str):
            raise KEKAccessError("Keychain helper's verify response had no accessible field")
        return accessible


# D2 (OWNER APPROVED): the one value every KEK item must actually carry. `verify_accessibility()`'s own
# job is to report the real, stored value, whatever it is -- this function is the separate, distinct place
# that enforces POLICY ("is it the right one"), never silently accepted if not.
EXPECTED_KEK_ACCESSIBILITY = "kSecAttrAccessibleWhenUnlockedThisDeviceOnly"


def verify_kek_accessibility_matches_expected(store: KeychainKEKStore) -> str:
    """Raises `KEKAccessError` if the real, stored accessibility value is not EXACTLY
    `EXPECTED_KEK_ACCESSIBILITY` -- never silently accepted, never merely logged as a warning. Returns the
    (matching) value on success, for callers that want it without a second call."""
    actual = store.verify_accessibility()
    if actual != EXPECTED_KEK_ACCESSIBILITY:
        raise KEKAccessError(f"KEK accessibility mismatch: expected {EXPECTED_KEK_ACCESSIBILITY!r}, got {actual!r}")
    return actual


def get_kek(store: KeychainKEKStore) -> bytes:
    """The one function every credential operation calls to obtain the KEK. Never retries internally (D5
    -- a request-triggered call gets exactly one attempt); a bounded retry belongs in a future background
    health-check, not here. Raises KEKNotFound/KEKAccessError unchanged from the store -- callers decide
    what "needs reauthorization" means for their own operation (see `_mark_needs_reauth`)."""
    return store.retrieve()


def get_or_create_kek(store: KeychainKEKStore) -> bytes:
    """Initial KEK setup: create-or-retrieve, race-tolerant exactly like app.workspaces.py::
    _ensure_owner_membership's own accepted P3.2.1 precedent -- attempt retrieve() first; only a
    KEKNotFound (never a KEKAccessError -- "locked"/"inaccessible" must NEVER be treated as "missing" and
    must NEVER trigger an attempt to create a replacement, D5/requirement 7) leads to an attempted create().

    If create() itself raises for ANY reason -- including a concurrent initializer having already won the
    race -- re-reads via retrieve() rather than assuming failure. An existing, readable KEK after a failed
    create means someone else already won; that is success, not an error, and this function never creates
    a second KEK as a result. If the re-read ALSO fails, the true state is genuinely unknown and this
    raises KEKAccessError, chaining both failures -- never silently treated as success.

    After a fresh create() that reports success, verifies the item is actually retrievable AND reads back
    byte-identical to what was just generated before returning -- a create() that "succeeds" by exit code
    but produces an unreadable or mismatched item is not success (this task's own explicit requirement).
    Never logs key material; logs only the store's own `reference()` identifier and exception types.
    """
    try:
        return store.retrieve()
    except KEKNotFound:
        pass
    new_key = secrets.token_bytes(32)
    try:
        store.create(new_key)
    except Exception as create_err:
        try:
            existing = store.retrieve()
        except Exception as read_err:
            log.error("kek_initialization_unverifiable reference=%s create_error=%s read_error=%s",
                       store.reference(), type(create_err).__name__, type(read_err).__name__)
            raise KEKAccessError(
                f"KEK creation failed ({type(create_err).__name__}) and the follow-up read to verify the "
                f"real state also failed ({type(read_err).__name__})") from read_err
        log.info("kek_already_existed_after_failed_create reference=%s create_error=%s",
                  store.reference(), type(create_err).__name__)
        return existing   # a concurrent initializer won the race -- their KEK is now the one everyone uses
    confirmed = store.retrieve()
    if confirmed != new_key:
        log.error("kek_readback_mismatch reference=%s", store.reference())
        raise KEKAccessError("KEK was created but did not read back identically -- refusing to proceed")
    log.info("kek_created_and_verified reference=%s", store.reference())
    return confirmed


def generate_dek() -> bytes:
    return secrets.token_bytes(32)


def _pack_aad(*parts: bytes) -> bytes:
    """Unambiguous, length-prefixed AAD encoding (SS23.5's own flagged requirement) -- naive concatenation
    of variable-length byte strings is ambiguous (`b"AB"+b"C"` == `b"A"+b"BC"`); this never is."""
    out = b""
    for p in parts:
        out += len(p).to_bytes(4, "big") + p
    return out


def _credential_aad(connector_id: ObjectId, credential_type: str, version: int) -> bytes:
    """D8 (OWNER APPROVED 2026-12-14, SS23.5 fix): binds the credential ciphertext to its own connector,
    credential type, AND version -- a stale ciphertext from before a refresh can never be replayed as
    current, because `version` changes on every refresh and is part of what the tag authenticates."""
    return _pack_aad(str(connector_id).encode(), credential_type.encode(), str(version).encode())


def _dek_wrap_aad(credential_id: ObjectId) -> bytes:
    """Binds the wrapped DEK to its own document's `_id`. Deliberately NOT version-sensitive: the DEK is
    expected to stay stable across ordinary token refreshes (only the credential ciphertext changes on a
    refresh; the DEK itself only changes on an actual KEK rotation) -- a real, disclosed asymmetry with
    `_credential_aad`, not an oversight (SS23.5)."""
    return _pack_aad(str(credential_id).encode())


def encrypt_credential(dek: bytes, plaintext: bytes, connector_id: ObjectId, credential_type: str,
                        version: int) -> tuple[bytes, bytes]:
    """Returns (ciphertext_with_tag, nonce). A fresh random 12-byte nonce every call -- GCM nonces must
    never repeat under the same key."""
    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(dek).encrypt(nonce, plaintext, _credential_aad(connector_id, credential_type, version))
    return ciphertext, nonce


def decrypt_credential(dek: bytes, ciphertext: bytes, nonce: bytes, connector_id: ObjectId,
                        credential_type: str, version: int) -> bytes:
    try:
        return AESGCM(dek).decrypt(nonce, ciphertext, _credential_aad(connector_id, credential_type, version))
    except InvalidTag as e:
        raise CredentialIntegrityError("credential ciphertext failed authentication") from e


def wrap_dek(kek: bytes, dek: bytes, credential_id: ObjectId) -> tuple[bytes, bytes]:
    nonce = secrets.token_bytes(12)
    wrapped = AESGCM(kek).encrypt(nonce, dek, _dek_wrap_aad(credential_id))
    return wrapped, nonce


def unwrap_dek(kek: bytes, wrapped_dek: bytes, nonce: bytes, credential_id: ObjectId) -> bytes:
    try:
        return AESGCM(kek).decrypt(nonce, wrapped_dek, _dek_wrap_aad(credential_id))
    except InvalidTag as e:
        raise CredentialIntegrityError("wrapped DEK failed authentication") from e


def _mark_needs_reauth(db, credential_id: ObjectId, connector_id: ObjectId, reason: str) -> None:
    """D5/D6: the one place a credential is ever moved to `needs_reauth` as a result of a KEK/integrity
    failure. Logs ids and a short, fixed reason code only -- never ciphertext, never key material."""
    db.connector_credentials.update_one({"_id": credential_id}, {"$set": {"status": "needs_reauth", "updated_at": time.time()}})
    log.error("credential_needs_reauth connector_id=%s credential_id=%s reason=%s", connector_id, credential_id, reason)


def create_credential(db, store: KeychainKEKStore, connector: dict, credential_type: str, plaintext: bytes) -> dict:
    """Create a new `connector_credentials` row for `connector`. `connector` must already be an
    authorized, resolved connector dict (e.g. from `app.connectors.get_connector_for_caller`) -- this
    function never looks one up itself, so it is structurally impossible to call without having already
    passed P3.2.3's own authorization gate.

    Raises ValueError for an unrecognized `credential_type` (D7). Raises `DuplicateKeyError`, UNCAUGHT, for
    a repeat (connector_id, credential_type) pair -- the unique index (db.py) is what actually enforces
    "exactly one credential per type per connector" (SS23.5 Finding 3); this function does not pre-check.
    """
    if credential_type not in CREDENTIAL_TYPES:
        raise ValueError(f"credential_type must be one of {sorted(CREDENTIAL_TYPES)}, got {credential_type!r}")
    kek = get_kek(store)
    dek = generate_dek()
    credential_id = ObjectId()
    version = 1
    ciphertext, nonce = encrypt_credential(dek, plaintext, connector["_id"], credential_type, version)
    wrapped_dek, dek_nonce = wrap_dek(kek, dek, credential_id)
    doc = {
        "_id": credential_id, "connector_id": connector["_id"], "credential_type": credential_type,
        "ciphertext": ciphertext, "nonce": nonce, "encrypted_dek": wrapped_dek, "dek_nonce": dek_nonce,
        "algorithm": ALGORITHM, "schema_version": SCHEMA_VERSION, "version": version,
        "kek_reference": store.reference(), "status": "active",
        "created_at": time.time(), "updated_at": time.time(), "rotated_at": None,
    }
    db.connector_credentials.insert_one(doc)
    return doc


def update_credential(db, store: KeychainKEKStore, credential_doc: dict, new_plaintext: bytes) -> dict:
    """A token refresh: re-encrypts under the SAME DEK (no KEK/DEK operation needed -- only an actual KEK
    rotation touches the DEK, see `rotate_kek`), bumps `version` so the AAD changes and the previous
    ciphertext can never be replayed as current (D8/SS23.5 fix). Returns the updated document."""
    kek = get_kek(store)
    try:
        dek = unwrap_dek(kek, credential_doc["encrypted_dek"], credential_doc["dek_nonce"], credential_doc["_id"])
    except CredentialIntegrityError:
        _mark_needs_reauth(db, credential_doc["_id"], credential_doc["connector_id"], "dek_unwrap_failed")
        raise
    new_version = credential_doc["version"] + 1
    ciphertext, nonce = encrypt_credential(
        dek, new_plaintext, credential_doc["connector_id"], credential_doc["credential_type"], new_version)
    db.connector_credentials.update_one(
        {"_id": credential_doc["_id"]},
        {"$set": {"ciphertext": ciphertext, "nonce": nonce, "version": new_version,
                  "updated_at": time.time(), "status": "active"}})
    return db.connector_credentials.find_one({"_id": credential_doc["_id"]})


def decrypt_credential_for_internal_use(db, store: KeychainKEKStore, connector: dict, credential_type: str) -> bytes:
    """The ONE function in this module that ever produces plaintext. Internal-only by convention and by
    construction: no router imports this module, and this function never returns anything through an API
    response (P3.1 SS10/SS11's own non-negotiable rule). `connector` must already be authorized by the
    caller (same contract as `create_credential`).

    On any KEK or integrity failure, marks the credential `needs_reauth` (D5/D6) and re-raises -- the
    caller sees the failure; the side effect of marking reauthorization-needed happens automatically, not
    left to every future caller to remember.
    """
    doc = db.connector_credentials.find_one({"connector_id": connector["_id"], "credential_type": credential_type})
    if doc is None:
        raise CredentialNotFound(f"no {credential_type!r} credential for connector_id={connector['_id']}")
    if doc["status"] != "active":
        raise CredentialNeedsReauth(f"credential_id={doc['_id']} status={doc['status']!r}")
    try:
        kek = get_kek(store)
    except (KEKNotFound, KEKAccessError) as e:
        _mark_needs_reauth(db, doc["_id"], doc["connector_id"], type(e).__name__)
        raise
    try:
        dek = unwrap_dek(kek, doc["encrypted_dek"], doc["dek_nonce"], doc["_id"])
        return decrypt_credential(dek, doc["ciphertext"], doc["nonce"], doc["connector_id"], credential_type, doc["version"])
    except CredentialIntegrityError:
        _mark_needs_reauth(db, doc["_id"], doc["connector_id"], "integrity_failed")
        raise


def rotate_kek(db, old_kek: bytes, new_kek: bytes, new_kek_reference: str) -> int:
    """Re-wraps every `connector_credentials` row's DEK from `old_kek` to `new_kek`. The credential
    `ciphertext`/`nonce` are NEVER touched -- the entire point of envelope encryption (SS21.5, restated
    mechanically here, not redesigned). Rows that fail to unwrap under `old_kek` are left untouched and
    logged, never guessed at, never silently dropped. Returns the count actually rotated."""
    rotated = 0
    for doc in db.connector_credentials.find({}):
        try:
            dek = unwrap_dek(old_kek, doc["encrypted_dek"], doc["dek_nonce"], doc["_id"])
        except CredentialIntegrityError:
            log.error("kek_rotation_unwrap_failed credential_id=%s", doc["_id"])
            continue
        new_wrapped, new_nonce = wrap_dek(new_kek, dek, doc["_id"])
        db.connector_credentials.update_one(
            {"_id": doc["_id"]},
            {"$set": {"encrypted_dek": new_wrapped, "dek_nonce": new_nonce,
                      "kek_reference": new_kek_reference, "rotated_at": time.time()}})
        rotated += 1
    return rotated


def delete_credentials_for_connector(db, connector_id: ObjectId) -> int:
    """Immediate, irreversible deletion of every credential owned by `connector_id` -- the P3.2.4 half of
    connector revocation (P3.1 SS11's already-approved rule). Called from
    `app.connectors.revoke_connector`'s own single, authorized extension point -- this function does not
    touch the `connectors` or `connector_permissions` collections itself."""
    result = db.connector_credentials.delete_many({"connector_id": connector_id})
    return result.deleted_count
