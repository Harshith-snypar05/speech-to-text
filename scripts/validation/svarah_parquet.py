"""Direct-parquet Svarah reader. Adapted from benchmarks/dataset_audit/svarah_adapter.py, recovered from git
history (commit 2acf930; removed from the tree in 2d46cd4 as part of an unrelated cleanup) -- not rewritten from
scratch. That script confirmed, from real Svarah parquet, that `audio_filepath` is a {"bytes": ..., "path": ...}
dict there -- unlike the /rows API (see SVARAH_SCHEMA_VERIFICATION.md), which wraps it as a list of
{"src": ..., "type": ...} with no filename at all. row_to_entry() in svarah_manifest.py already expects a dict
with a "path" key, so it needs no change for this path -- only this new reader is new.

No execution against real data has happened: no parquet file exists on this machine as of this module's
creation (downloading one is a separate, not-yet-authorized step). Tests use a synthetic parquet file built with
fabricated rows, never real Svarah content.

Metadata only, by design: `read_rows()` yields each row's full column dict (matching what the historical adapter
iterated), but `build_manifest()` -- the function anything else in this directory should call -- passes rows
through svarah_manifest.row_to_entry(), which reads only `audio_filepath["path"]` for the filename and never
touches `audio_filepath["bytes"]`. The bytes value is present in the dict pyarrow hands back (pyarrow doesn't
cleanly prune struct subfields through the plain `columns=` filter), but nothing here decodes it, writes it, or
passes it anywhere -- it is read into memory as a side effect of reading the row and then only ever ignored.
Actually avoiding that in-memory materialization (if a future pyarrow API makes true subfield pruning
straightforward) is a possible later improvement, not required for the "no audio processing" boundary to hold:
nothing currently reads, decodes or persists the bytes value.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterator

import pyarrow.parquet as pq

from svarah_manifest import SvarahManifestEntry, row_to_entry


def read_rows(parquet_dir: str | Path, batch_size: int = 64) -> Iterator[tuple[dict, int]]:
    """Yields (row_dict, row_idx) for every row across every .parquet file under parquet_dir, in sorted filename
    order, row_idx counting up across files -- same traversal order as the historical adapter's rows()."""
    pdir = Path(parquet_dir)
    files = sorted(pdir.glob("**/*.parquet"))
    if not files:
        raise FileNotFoundError(f"no .parquet files under {pdir}")
    idx = 0
    for f in files:
        for batch in pq.ParquetFile(f).iter_batches(batch_size=batch_size):
            for row in batch.to_pylist():
                yield row, idx
                idx += 1


def build_manifest(parquet_dir: str | Path) -> list[SvarahManifestEntry]:
    """All rows, mapped through svarah_manifest.row_to_entry() -- the single place column names and the
    audio-filename convention are interpreted, shared with every other retrieval path in this directory."""
    return [row_to_entry(row, idx) for row, idx in read_rows(parquet_dir)]
