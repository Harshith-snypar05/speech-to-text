"""Deterministic, L1-stratified sample selection from an already-built Svarah manifest. Pure function over
already-local metadata (the manifest.json built by build_svarah_manifest.py) -- touches no audio, no parquet, no
network. Reuses the historical Windows adapter's round-robin-by-L1 algorithm (svarah_adapter.py cmd_export,
recovered from git history 2acf930) rather than inventing a new sampling method.
"""
from __future__ import annotations

import random


def select_pilot(entries: list[dict], n: int = 50, seed: int = 0) -> list[dict]:
    """entries: manifest entries (dicts with at least an "l1" key). Shuffles within each L1 group (seeded, so
    repeatable), then round-robins across L1 groups in sorted order so no single language can dominate a small
    sample -- same algorithm as svarah_adapter.py's cmd_export. Returns at most n entries; fewer if the input has
    fewer than n total."""
    by_l1: dict[str, list[dict]] = {}
    for e in entries:
        by_l1.setdefault(e["l1"], []).append(e)
    rng = random.Random(seed)
    for v in by_l1.values():
        rng.shuffle(v)
    picked: list[dict] = []
    while any(by_l1.values()) and len(picked) < n:
        for k in sorted(by_l1):
            if by_l1[k] and len(picked) < n:
                picked.append(by_l1[k].pop())
    return picked
