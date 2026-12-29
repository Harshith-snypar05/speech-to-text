"""Pure config-parsing for the second-pass refiner. Deliberately zero heavy imports -- parakeet_relay.py loads
the real Parakeet model as an import-time side effect (discovered 2026-12-09, not inside main() as assumed), so
anything meant to be unit-tested safely must live somewhere that doesn't pull that module in."""
from __future__ import annotations


def parse_refine_timeout(raw: str | None) -> float | None:
    """STT_REFINE_TIMEOUT_S's value -> a valid positive float, or None if unset/blank (caller should then leave
    Refiner's own default in place) or invalid (caller should warn and fall back, not crash the relay over a
    malformed env var)."""
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if value > 0 else None
