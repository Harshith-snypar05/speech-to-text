"""P3.2.5 OAuth logging hardening -- local-validation entrypoint tests (plan doc SS36). Executes each
script's own `__main__` block directly via runpy, with `uvicorn.run` mocked out -- no real server starts,
no real Keychain/MongoDB/provider is touched. Confirms the ACTUAL call received `access_log=False`, not
just that the string appears somewhere in the source."""
import runpy
import sys
from pathlib import Path

import pytest

from app import db as dbmod

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = {
    "mac": REPO_ROOT / "scripts" / "local_validation_mac" / "local_api.py",
    "windows": REPO_ROOT / "scripts" / "local_validation" / "local_api.py",
}


@pytest.fixture
def _clean_env(monkeypatch):
    monkeypatch.setenv("SCRIPTLIV_JWT_SECRET", "test-secret")
    monkeypatch.setenv("SCRIPTLIV_RELAY_SECRET", "test-relay-secret")
    monkeypatch.delenv("MONGODB_URI", raising=False)
    for k in ("STRIPE_SECRET_KEY", "CASHFREE_APP_ID", "CASHFREE_SECRET_KEY", "RESEND_API_KEY", "SMTP_HOST"):
        monkeypatch.delenv(k, raising=False)
    yield
    dbmod._db = None   # these scripts call dbmod.set_db() themselves -- never leak that into later tests


class _FakeUvicorn:
    """Stands in for the real `uvicorn` module. `.run` records exactly what it was called with."""
    captured_app = None
    captured_kwargs = None

    @classmethod
    def run(cls, app, **kwargs):
        cls.captured_app = app
        cls.captured_kwargs = kwargs


def _run_script_with_mocked_uvicorn(script_path, monkeypatch):
    _FakeUvicorn.captured_app = None
    _FakeUvicorn.captured_kwargs = None
    monkeypatch.setitem(sys.modules, "uvicorn", _FakeUvicorn)
    runpy.run_path(str(script_path), run_name="__main__")
    return _FakeUvicorn.captured_app, _FakeUvicorn.captured_kwargs


@pytest.mark.parametrize("script_path", SCRIPTS.values(), ids=SCRIPTS.keys())
def test_local_validation_entrypoint_disables_uvicorn_access_log(script_path, _clean_env, monkeypatch):
    _, kwargs = _run_script_with_mocked_uvicorn(script_path, monkeypatch)
    assert kwargs["access_log"] is False


@pytest.mark.parametrize("script_path", SCRIPTS.values(), ids=SCRIPTS.keys())
def test_local_validation_entrypoint_preserves_existing_arguments(script_path, _clean_env, monkeypatch):
    """The fix adds exactly one new argument -- host, port resolution, and log_level are unchanged."""
    _, kwargs = _run_script_with_mocked_uvicorn(script_path, monkeypatch)
    assert kwargs["host"] == "127.0.0.1"
    assert kwargs["log_level"] == "warning"
    assert isinstance(kwargs["port"], int)


@pytest.mark.parametrize("script_path", SCRIPTS.values(), ids=SCRIPTS.keys())
def test_local_validation_entrypoint_runs_the_real_app_with_redaction_middleware_intact(script_path, _clean_env, monkeypatch):
    """Confirms these scripts pass uvicorn.run the SAME `app.main.app` singleton everything else in this
    suite uses -- never a separately constructed app that might be missing the redaction middleware."""
    app_obj, _ = _run_script_with_mocked_uvicorn(script_path, monkeypatch)
    from app.main import app as real_app
    assert app_obj is real_app
    dispatch_names = [m.kwargs.get("dispatch").__name__ for m in real_app.user_middleware if m.kwargs.get("dispatch")]
    assert "redacted_access_log" in dispatch_names


@pytest.mark.parametrize("script_path", SCRIPTS.values(), ids=SCRIPTS.keys())
def test_local_validation_entrypoint_source_contains_access_log_false(script_path):
    """Belt-and-suspenders source check alongside the behavioral test above."""
    assert "access_log=False" in script_path.read_text()
