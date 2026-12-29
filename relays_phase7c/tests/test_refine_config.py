"""Tests for core/refine_config.py. Deliberately does NOT import parakeet_relay -- that module loads the real
Parakeet model as an import-time side effect (discovered 2026-12-09 while trying to test this exact function the
wrong way), which is why this parsing logic was pulled out into its own zero-dependency module in the first
place."""
from core.refine_config import parse_refine_timeout


def test_valid_positive_value():
    assert parse_refine_timeout("10.0") == 10.0
    assert parse_refine_timeout("0.5") == 0.5


def test_unset_or_blank_returns_none():
    assert parse_refine_timeout(None) is None
    assert parse_refine_timeout("") is None


def test_non_numeric_returns_none_not_a_crash():
    assert parse_refine_timeout("abc") is None
    assert parse_refine_timeout("ten") is None


def test_non_positive_returns_none():
    assert parse_refine_timeout("0") is None
    assert parse_refine_timeout("-5") is None
    assert parse_refine_timeout("-0.1") is None
