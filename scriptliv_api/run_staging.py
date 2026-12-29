"""Start the ScriptLiv API for staging on 127.0.0.1:8790. Loads staging_secrets/api.env (never printed)."""
import os
import pathlib
import sys

root = pathlib.Path(__file__).resolve().parent
env = root.parent / "staging_secrets" / "api.env"
for line in env.read_text(encoding="utf8").splitlines():
    if line.strip() and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())
# Email provider settings (Resend / Gmail) and meeting-intelligence LLM settings (Phase 2) live in the
# repo-root .env; take only those keys. api.env wins on conflict.
_ROOT_ENV_KEYS = ("RESEND_", "GMAIL_", "EMAIL_", "GEMINI_", "LLM_PROVIDER")
root_env = root.parent / ".env"
if root_env.exists():
    for line in root_env.read_text(encoding="utf8").splitlines():
        if line.strip() and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if k.strip().startswith(_ROOT_ENV_KEYS) and v.strip():
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
sys.path.insert(0, str(root))

import uvicorn  # noqa: E402

if __name__ == "__main__":
    # access_log=False: uvicorn's own access logger prints the full request line including the query
    # string -- a real leak for /v1/oauth/callback?state=...&code=.... app.main's own redacted_access_log
    # middleware (method + path only, never the query string) is the sole access-log line this process
    # produces (plan doc SS35).
    uvicorn.run("app.main:app", host="127.0.0.1", port=int(os.environ.get("SCRIPTLIV_API_PORT", "8790")),
                log_level="info", access_log=False)
