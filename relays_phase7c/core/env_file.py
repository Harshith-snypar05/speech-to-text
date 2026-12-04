"""Explicit, opt-in loading of a KEY=VALUE env file for the relay launchers.

Nothing in here runs at import time, and nothing here knows where any
particular secrets file lives. Importing the relay (or the supervisor) must
never read a file or change os.environ: tests, benchmarks and local
validation runs import those modules, and they must not be able to pick up
staging credentials as a side effect.

A launcher that wants an env file says so by setting STT_ENV_FILE to its path
(or by calling load_env_file itself) and invoking load_opt_in_env_file()
from its __main__ entry point, before any module that reads STT_* settings
at import (core.config, core.billing) is imported.
"""
import os
from pathlib import Path

ENV_FILE_VAR = "STT_ENV_FILE"


def parse_env_file(text: str) -> dict[str, str]:
    """KEY=VALUE lines; blank lines and lines starting with # are skipped."""
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def load_env_file(path, environ=None) -> list[str]:
    """Reads `path` and sets each key that is not already set (explicit
    environment variables always win). Returns the keys it set (names only).
    A missing file raises: asking for a file and silently not getting it
    would start a process with the wrong configuration."""
    environ = os.environ if environ is None else environ
    values = parse_env_file(Path(path).read_text(encoding="utf8"))
    applied = []
    for key, value in values.items():
        if key not in environ:
            environ[key] = value
            applied.append(key)
    return applied


def load_opt_in_env_file(environ=None) -> list[str]:
    """Loads the file named by STT_ENV_FILE, if that variable is set and
    non-empty. Does nothing otherwise."""
    environ = os.environ if environ is None else environ
    path = environ.get(ENV_FILE_VAR, "").strip()
    if not path:
        return []
    return load_env_file(path, environ)
