"""Reproducible result manifest: JSON-backed store keyed by entry id, supporting resume (skip ids already
present) and duplicate detection (same id seen twice in one run). Dataset-agnostic -- works for Svarah entries or
anything else shaped like {"id": ..., ...}.

Reproducibility: save() always writes entries sorted by id, so the output file's byte content depends only on
what was evaluated, not the order a run happened to process rows in -- two runs over the same inputs produce an
identical file, which is what makes a before/after diff across runs meaningful.

Does not itself call any model, fetch any dataset, or write audio -- it only persists whatever dict a caller
already produced.
"""
from __future__ import annotations

import json
from pathlib import Path


class DuplicateEntryError(Exception):
    pass


class ResultManifest:
    def __init__(self):
        self._by_id: dict[str, dict] = {}

    @classmethod
    def load(cls, path: str | Path) -> "ResultManifest":
        """Empty manifest if the file doesn't exist yet -- that's the normal "nothing processed so far" state,
        not an error, so a resume loop can call this unconditionally on first run."""
        m = cls()
        p = Path(path)
        if p.exists():
            for entry in json.loads(p.read_text()):
                m._by_id[entry["id"]] = entry
        return m

    def has(self, entry_id: str) -> bool:
        """Resume support: a caller's processing loop should skip any id this returns True for."""
        return entry_id in self._by_id

    def add(self, entry: dict, allow_overwrite: bool = False) -> None:
        """Raises DuplicateEntryError on a repeated id unless allow_overwrite=True -- silently overwriting a
        result would hide a real bug (the same row processed twice in one run, or two different rows colliding
        on id generation) rather than surface it."""
        eid = entry["id"]
        if eid in self._by_id and not allow_overwrite:
            raise DuplicateEntryError(f"duplicate id in this run: {eid!r}")
        self._by_id[eid] = entry

    def __len__(self) -> int:
        return len(self._by_id)

    def __iter__(self):
        return iter(self.entries())

    def entries(self) -> list[dict]:
        """All entries, sorted by id -- see module docstring on why order is fixed here rather than left as
        insertion order."""
        return [self._by_id[k] for k in sorted(self._by_id)]

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.entries(), indent=2, sort_keys=True))
