"""MongoDB access. One process-wide database handle; tests swap it with mongomock via set_db()."""
import threading

from pymongo import ASCENDING, MongoClient

from .config import get_settings

_db = None
_lock = threading.Lock()


def set_db(db):
    global _db
    _db = db
    ensure_indexes(db)


def get_db():
    global _db
    if _db is None:
        with _lock:
            if _db is None:
                s = get_settings()
                if not s.mongodb_uri:
                    raise RuntimeError("MONGODB_URI is not set")
                client = MongoClient(s.mongodb_uri, serverSelectionTimeoutMS=8000, appName="scriptliv-api")
                _db = client[s.mongodb_db]
                ensure_indexes(_db)
    return _db


def _per_user(coll):
    """One document per user. Unique when existing data allows it; otherwise fall back to a plain index instead of failing startup."""
    try:
        coll.create_index("user_id", unique=True)
    except Exception:
        coll.create_index("user_id")


def ensure_indexes(db):
    db.users.create_index("email", unique=True)
    db.users.create_index("deleting", sparse=True)   # recovery sweep and barriers: tombstoned accounts only (sparse = tiny)
    db.throttle.create_index("expires_at", expireAfterSeconds=0)   # attempt-limit hits expire on their own
    db.throttle.create_index([("key", ASCENDING), ("ts", ASCENDING)])
    db.subscriptions.create_index("user_id", unique=True)
    # webhook / retry lookups by provider ids (previously collection scans). Sparse, not partial: the planner uses a sparse
    # index for an equality match, but cannot prove an equality satisfies a partial {"$type": "string"} filter.
    for f in ("provider_customer_id", "provider_subscription_id"):
        db.subscriptions.create_index(f, sparse=True)
    _per_user(db.settings)          # read on every authorize()
    _per_user(db.billing_details)
    db.usage_sessions.create_index([("user_id", ASCENDING), ("ended_at", ASCENDING), ("last_report_at", ASCENDING)])  # open-session / reservation scan
    db.addons.create_index([("user_id", ASCENDING), ("expires_at", ASCENDING)])
    db.usage_sessions.create_index("session_id", unique=True)
    db.usage_sessions.create_index([("user_id", ASCENDING), ("started_at", ASCENDING)])
    db.usage_minutes.create_index([("session_id", ASCENDING), ("minute", ASCENDING)], unique=True)
    db.usage_ledger.create_index([("user_id", ASCENDING), ("period_start", ASCENDING)])
    db.sessions.create_index("session_id", unique=True)
    db.sessions.create_index("owner_id")
    db.sessions.create_index("share_token", unique=True, sparse=True)
    db.email_tokens.create_index("token_hash", unique=True)
    # spent/expired tokens disappear a day after they expire (TTL index on a real date field)
    db.email_tokens.create_index("expires_dt", expireAfterSeconds=86400)
    db.email_tokens.create_index([("user_id", ASCENDING), ("kind", ASCENDING), ("used", ASCENDING)])
    db.email_deliveries.create_index([("user_id", ASCENDING), ("ts", ASCENDING)])
    db.payments.create_index([("user_id", ASCENDING), ("created_at", ASCENDING)])
    # a provider event / payment reference can be applied only once, even when delivered twice at the same moment
    db.provider_events.create_index("event_id", unique=True)
    db.payments.create_index("provider_ref", unique=True, partialFilterExpression={"provider_ref": {"$type": "string"}})
    db.artifacts.create_index([("session_id", ASCENDING), ("type", ASCENDING)], unique=True)
    # Ask This Meeting (Phase 2, Milestone 7): append-only, not unique -- many turns per session.
    db.qa_turns.create_index([("session_id", ASCENDING), ("created_at", ASCENDING)])
    # Evaluation Feedback (Phase 2, Milestone 9): append-only, not unique -- many feedback entries per session.
    db.feedback.create_index([("session_id", ASCENDING), ("created_at", ASCENDING)])
    # Workspace membership (Phase 3, Milestone 3.2.1): one membership per (workspace, user) pair.
    db.workspace_memberships.create_index([("workspace_id", ASCENDING), ("user_id", ASCENDING)], unique=True)
    # Connector ownership (Phase 3, Milestone 3.2.3): owner_canonical is the one field authorization code
    # queries directly (personal:<user_id> / shared:<workspace_id>, reusing WorkspaceIdentity's own scheme).
    db.connectors.create_index("owner_canonical")
    # D2 cleanup lookup ("every connector this shared workspace owns") -- sparse, since a personal
    # connector's owner_workspace_id is always None.
    db.connectors.create_index("owner_workspace_id", sparse=True)
    # D1 (OWNER APPROVED 2026-12-12): multiple connectors per provider are allowed -- deliberately no unique
    # index on (owner_canonical, provider).
    db.connector_permissions.create_index("connector_id")
    # One role-grant per (connector, role) -- partial, since grantee_role is only set when grantee_kind="role".
    db.connector_permissions.create_index([("connector_id", ASCENDING), ("grantee_role", ASCENDING)], unique=True,
                                          partialFilterExpression={"grantee_kind": "role"})
    # One user-grant per (connector, user) -- partial, since grantee_user_id is only set when grantee_kind="user".
    # Also serves D2's cleanup query directly (connector_id in [...] AND grantee_user_id == X).
    db.connector_permissions.create_index([("connector_id", ASCENDING), ("grantee_user_id", ASCENDING)], unique=True,
                                          partialFilterExpression={"grantee_kind": "user"})
    # Encrypted connector credentials (Phase 3, Milestone 3.2.4): exactly one credential per (connector,
    # type) pair -- makes the credential ciphertext's own AAD context actually unique, not merely assumed
    # to be (OWNER APPROVED 2026-12-14, phase3_2_implementation_plan.md SS23.5 Finding 3).
    db.connector_credentials.create_index([("connector_id", ASCENDING), ("credential_type", ASCENDING)], unique=True)
    # OAuth pending-authorization records (Phase 3, Milestone 3.2.5, Stage 1, plan doc SS34): short-lived,
    # self-expiring at the exact moment stamped in `expires_at_dt` -- never a long-lived credential, same
    # TTL pattern as db.throttle above. `expires_at_dt` exists ONLY for this index; every application-
    # level expiry check uses the separate `created_at` epoch float instead (see
    # app/oauth_foundation.py::create_pending_authorization's own docstring for why). Lookup is by
    # `state` directly.
    db.oauth_pending_states.create_index("expires_at_dt", expireAfterSeconds=0)
    db.oauth_pending_states.create_index("state", unique=True)
    # OAuth audit events (Phase 3, Milestone 3.2.5, Stage 2, plan doc SS36, OWNER AUTHORIZED 2026-12-28):
    # append-only, never updated or deleted by application code; queried by connector for its own history.
    db.oauth_audit_events.create_index([("connector_id", ASCENDING), ("at", ASCENDING)])
    # Concurrent-refresh coordination (Stage 2): a credential claimed for refresh must be found quickly
    # by (_id, refreshing) in the atomic find_one_and_update in app/oauth_foundation.py::
    # claim_credential_for_refresh -- the existing _id index alone already covers the single-document
    # lookup; no separate index needed for the boolean `refreshing` field at this scale.
    # CalendarEventReference (P3.3 Workstream B, OWNER AUTHORIZED 2026-12-29): one reference per (connector,
    # provider event) pair -- enforces "no duplicate reference for the same provider event" and backs the
    # atomic upsert in app/calendar_events.py::associate_calendar_event.
    db.calendar_event_references.create_index([("connector_id", ASCENDING), ("external_event_id", ASCENDING)], unique=True)
    # Deletion-cascade lookup ("every reference this session has") and the authorization-scoped listing
    # query -- sparse on session_id since it is nullable per the approved SS10 entity spec.
    db.calendar_event_references.create_index("session_id", sparse=True)
    db.calendar_event_references.create_index("owner_canonical")
    # ActionProposal (P3.3 Workstream D, OWNER AUTHORIZED 2026-12-29): one proposal per source action item
    # per artifact version -- enforces the approved 1:1 action-item-to-issue mapping (ADR-005) and backs the
    # atomic upsert in app/action_proposals.py::generate_action_proposal.
    db.action_proposals.create_index(
        [("artifact_id", ASCENDING), ("artifact_version", ASCENDING), ("action_item_index", ASCENDING)], unique=True)
    db.action_proposals.create_index("session_id")
