"""Local-only ScriptLiv API for the real-ASR validation. Windows-only validation helper; changes nothing else in the repo.

The real FastAPI app from scriptliv_api on 127.0.0.1, backed by an in-memory mongomock database that is gone when the
process exits. No staging secrets, no Atlas, no payment or mail provider, no network beyond loopback. Secrets come from the
environment (validation_env.ps1 generates throw-away ones); the script refuses to start without them or if a real database
URI is present.

Known limit: the relay's optional Mongo mirror (core/mongo_mirror.py, needs MONGODB_URI) cannot reach an in-memory database
that lives in another process. Live partials/finals over the websocket work; saved history and editing of what the relay
produced do not, until a local MongoDB exists (not installed; an owner decision).
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]   # repo root (this file is scripts/local_validation/local_api.py)
for need in ("SCRIPTLIV_JWT_SECRET", "SCRIPTLIV_RELAY_SECRET"):
    if not os.environ.get(need):
        sys.exit(f"refusing to start: {need} is not set (dot-source validation_env.ps1 first)")
if os.environ.get("MONGODB_URI"):
    sys.exit("refusing to start: MONGODB_URI is set; this API must only use the in-memory database")
for k in ("STRIPE_SECRET_KEY", "CASHFREE_APP_ID", "CASHFREE_SECRET_KEY", "RESEND_API_KEY", "SMTP_HOST"):
    os.environ.pop(k, None)

sys.path.insert(0, str(ROOT / "scriptliv_api"))

import mongomock  # noqa: E402
import uvicorn  # noqa: E402

from app import db as dbmod  # noqa: E402

dbmod.set_db(mongomock.MongoClient().scriptliv_local_validation)
from app.main import app  # noqa: E402

if __name__ == "__main__":
    # access_log=False: uvicorn's own access logger prints the full request line including the query
    # string -- a real leak for /v1/oauth/callback?state=...&code=.... app.main's own redacted_access_log
    # middleware (method + path only, never the query string) is the sole access-log line this process
    # produces (plan doc SS36).
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("SCRIPTLIV_API_PORT", "8790")),
                log_level="warning", access_log=False)
