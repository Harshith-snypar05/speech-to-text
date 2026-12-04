"""Importing the relay or the supervisor must not read an env file or change os.environ.

Root cause this guards: both modules used to load staging_secrets/api.env at import time, so any test
(or benchmark) that imported them silently picked up MONGODB_URI, SCRIPTLIV_RELAY_SECRET, etc. The conftest
`no_real_mirror` fixture only hid the MONGODB_URI part of that. These tests check the cause, in a fresh
interpreter so earlier imports in the pytest process cannot mask it:

- an audit hook records every file the interpreter opens during the import; none may be under staging_secrets
- os.environ is identical before and after the import
- the opt-in loader (STT_ENV_FILE) only reads the file it is told to read, and explicit variables win

Nothing here reads the real staging_secrets directory.
"""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from core import env_file

RELAYS_DIR = Path(__file__).resolve().parent.parent

# Variables a leaked staging file would bring in; scrubbed from the child's starting environment so a
# developer's own shell cannot make the test pass or fail.
SENSITIVE = ("MONGODB_URI", "MONGODB_DB", "SCRIPTLIV_API_URL", "SCRIPTLIV_RELAY_SECRET", "STT_ENV_FILE")

CHILD = textwrap.dedent("""
    import json, os, sys
    opened = []
    def hook(event, args):
        if event == "open":
            opened.append(str(args[0]))
    sys.addaudithook(hook)
    before = dict(os.environ)
    sys.path.insert(0, {relays_dir!r})
    for name in {modules!r}:
        __import__(name)
    after = dict(os.environ)
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    leaked = [p for p in opened if "staging_secrets" in p.replace("\\\\", "/")]
    print(json.dumps({{"changed": changed, "leaked": leaked}}))
""")


def _clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in SENSITIVE}
    env["STT_ENGINE"] = "eou120m"   # worker-process engine: no model is loaded by the import
    env.update(extra)
    return env


def _import_in_fresh_interpreter(modules, env):
    code = CHILD.format(relays_dir=str(RELAYS_DIR), modules=list(modules))
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env,
                          cwd=str(RELAYS_DIR), timeout=120)
    assert proc.returncode == 0, f"import failed:\n{proc.stderr[-2000:]}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("module", ["parakeet_relay", "supervisor"])
def test_import_does_not_read_staging_secrets_or_change_environ(module):
    result = _import_in_fresh_interpreter([module], _clean_env())
    assert result["leaked"] == [], f"{module} opened a staging_secrets file at import"
    assert result["changed"] == [], f"{module} changed os.environ at import: {result['changed']}"


def test_import_leaves_mongo_and_relay_secrets_unset():
    probe = textwrap.dedent("""
        import json, os, sys
        sys.path.insert(0, %r)
        import parakeet_relay, supervisor
        print(json.dumps([k for k in %r if k in os.environ]))
    """) % (str(RELAYS_DIR), SENSITIVE)
    proc = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, env=_clean_env(),
                          cwd=str(RELAYS_DIR), timeout=120)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert json.loads(proc.stdout.strip().splitlines()[-1]) == []


def test_audit_guard_actually_detects_a_staging_secrets_read(tmp_path):
    """Guards the guard: the same hook must flag a read of a path under staging_secrets."""
    secrets = tmp_path / "staging_secrets"
    secrets.mkdir()
    (secrets / "api.env").write_text("MONGODB_URI=not-a-real-uri\n", encoding="utf8")
    probe = textwrap.dedent("""
        import json, sys
        opened = []
        sys.addaudithook(lambda e, a: opened.append(str(a[0])) if e == "open" else None)
        open(%r, encoding="utf8").read()
        print(json.dumps([p for p in opened if "staging_secrets" in p.replace("\\\\", "/")]))
    """) % str(secrets / "api.env")
    proc = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert len(json.loads(proc.stdout.strip().splitlines()[-1])) == 1


@pytest.mark.parametrize("filename", ["parakeet_relay.py", "supervisor.py"])
def test_launcher_sources_do_not_hardcode_the_staging_secrets_path(filename):
    source = (RELAYS_DIR / filename).read_text(encoding="utf8")
    assert "staging_secrets" not in source


def test_relay_loads_opt_in_env_file_only_under_main_and_before_config_import():
    source = (RELAYS_DIR / "parakeet_relay.py").read_text(encoding="utf8")
    main_guard = source.index('if __name__ == "__main__":\n    load_opt_in_env_file()')
    assert main_guard < source.index("from core.config import"), "env file must be loaded before core.config reads STT_* at import"
    assert source.count("load_opt_in_env_file()") == 1


# --- the opt-in loader itself ------------------------------------------------

def test_parse_skips_blank_and_comment_lines_and_splits_on_first_equals():
    text = "# comment\n\nA=1\n B = two=parts \nnot a pair\n"
    assert env_file.parse_env_file(text) == {"A": "1", "B": "two=parts"}


def test_load_sets_missing_keys_and_explicit_values_win(tmp_path):
    path = tmp_path / "x.env"
    path.write_text("KEEP=from-file\nNEW=from-file\n", encoding="utf8")
    environ = {"KEEP": "explicit"}
    applied = env_file.load_env_file(path, environ)
    assert environ == {"KEEP": "explicit", "NEW": "from-file"}
    assert applied == ["NEW"]


def test_opt_in_does_nothing_without_the_variable(tmp_path):
    environ = {}
    assert env_file.load_opt_in_env_file(environ) == []
    assert environ == {}
    environ = {"STT_ENV_FILE": "   "}
    assert env_file.load_opt_in_env_file(environ) == []
    assert environ == {"STT_ENV_FILE": "   "}


def test_opt_in_loads_exactly_the_named_file(tmp_path):
    path = tmp_path / "local.env"
    path.write_text("SCRIPTLIV_API_URL=http://127.0.0.1:1\n", encoding="utf8")
    environ = {"STT_ENV_FILE": str(path)}
    assert env_file.load_opt_in_env_file(environ) == ["SCRIPTLIV_API_URL"]
    assert environ["SCRIPTLIV_API_URL"] == "http://127.0.0.1:1"


def test_opt_in_with_a_missing_file_fails_loudly(tmp_path):
    with pytest.raises(FileNotFoundError):
        env_file.load_opt_in_env_file({"STT_ENV_FILE": str(tmp_path / "missing.env")})


def test_importing_the_loader_module_does_nothing():
    result = _import_in_fresh_interpreter(["core.env_file"], _clean_env())
    assert result["changed"] == [] and result["leaked"] == []
