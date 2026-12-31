import logging
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

access_log = logging.getLogger("scriptliv.access")

from . import account_deletion
from . import google_calendar_adapter
from . import oauth_jira_adapter
from .config import get_settings, production_problems
from .db import get_db
from .routers import account, action_proposals, admin, billing, connectors, intelligence, internal, meeting_preparation, oauth, sessions, usage_routes, workspaces

if os.environ.get("SCRIPTLIV_ENV", "").lower() == "production":
    _problems = production_problems()
    if _problems:
        raise RuntimeError("Refusing to start in production: " + "; ".join(_problems))

# P3.2.5 Stage 2 (OWNER AUTHORIZED 2026-12-28, sandbox-only): activates Jira ONLY if every required
# JIRA_* env var is set (see app/config.py, app/oauth_jira_adapter.py::configure_jira_from_env). A no-op,
# never an error, when they are absent -- Jira then stays on DisconnectedAdapter like every other
# provider. Logs activation state but never a secret value.
access_log.info("oauth_jira_configured=%s", oauth_jira_adapter.configure_jira_from_env(get_settings()))
# P3.3 Workstream A (OWNER AUTHORIZED 2026-12-29): same no-op-when-unconfigured pattern as Jira above.
access_log.info("oauth_google_calendar_configured=%s", google_calendar_adapter.configure_google_calendar_from_env(get_settings()))

# Interactive docs / openapi.json list every route (incl. /internal/*); published only when explicitly enabled for local dev.
_DOCS = os.environ.get("SCRIPTLIV_ENABLE_DOCS", "").lower() in ("1", "true", "yes")
@asynccontextmanager
async def lifespan(_: FastAPI):
    """Start the bounded background sweep that finishes interrupted account deletions (see account_deletion.py). It is a
    daemon thread whose first run is one interval after start-up, so it never delays the API coming up."""
    stop = account_deletion.start_recovery_loop(get_db)
    try:
        yield
    finally:
        stop()


app = FastAPI(title="ScriptLiv API", version="0.1.0", lifespan=lifespan,
              docs_url="/docs" if _DOCS else None, redoc_url="/redoc" if _DOCS else None,
              openapi_url="/openapi.json" if _DOCS else None)

app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_methods=["*"], allow_headers=["*"],
                   allow_credentials=False)


@app.middleware("http")
async def redacted_access_log(request: Request, call_next):
    """The ONE access-log line every request produces: method, PATH ONLY (never `request.url.query`,
    never the raw query string), status, duration. Added specifically because uvicorn's own default
    access logger prints the full request line INCLUDING the query string -- verified live: a GET to
    `/v1/oauth/callback?state=...&code=...` puts both the OAuth `state` and the raw authorization `code`
    in cleartext in that log. `run_staging.py` disables uvicorn's own access log
    (`access_log=False`) specifically so this redacted line is the only one produced for a request made
    through that entrypoint -- an operator starting uvicorn any other way (e.g. the bare `uvicorn
    app.main:app` CLI for local dev) must pass `--no-access-log` themselves; that invocation lives outside
    this repository and cannot be forced from here.

    Never logs headers (an `Authorization: Bearer ...` header would otherwise leak the same way) or the
    request body."""
    start = time.monotonic()
    response = await call_next(request)
    duration_ms = (time.monotonic() - start) * 1000
    access_log.info("%s %s -> %d (%.1fms)", request.method, request.url.path, response.status_code, duration_ms)
    return response


@app.exception_handler(HTTPException)
async def http_error(_: Request, exc: HTTPException):
    d = exc.detail if isinstance(exc.detail, dict) else {"code": "error", "message": str(exc.detail)}
    return JSONResponse({"error": d}, status_code=exc.status_code)


_FIELD_HELP = {
    "email": "Enter a valid email address.",
    "new_email": "Enter a valid email address.",
    "password": "Enter your password.",
    "new_password": "Password must be at least 8 characters.",
    "current_password": "Enter your current password.",
    "name": "Enter a name (up to 80 characters).",
    "title": "Enter a title (up to 120 characters).",
}


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    """Turn pydantic's field report into one plain sentence a person can act on."""
    msg = "Some of the details look wrong. Check what you entered and try again."
    for e in exc.errors():
        field = next((str(x) for x in reversed(e.get("loc", ())) if isinstance(x, str) and x not in ("body", "query")), "")
        if field in _FIELD_HELP:
            msg = _FIELD_HELP[field]
            break
    return JSONResponse({"error": {"code": "invalid_input", "message": msg}}, status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(_: Request, exc: Exception):
    return JSONResponse({"error": {"code": "server_error", "message": "Something went wrong on our side. Nothing was lost; please try again in a moment."}}, status_code=500)


@app.get("/healthz")
def healthz():
    """Liveness plus a database round trip, so a load balancer stops routing to an instance that cannot reach MongoDB."""
    try:
        get_db().command("ping")
    except Exception:
        return JSONResponse({"ok": False, "db": "unreachable"}, status_code=503)
    return {"ok": True}


for r in (account.router, admin.router, billing.router, usage_routes.router, sessions.router, internal.router, intelligence.router,
          workspaces.router, connectors.router, oauth.router, meeting_preparation.router, action_proposals.router):
    app.include_router(r)
