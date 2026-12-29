"""Thin client for the public Hugging Face datasets-server API (https://datasets-server.huggingface.co). Dataset-
agnostic -- nothing here is Svarah-specific; svarah_manifest.py handles that layer.

Three endpoints, matching requirement 1 (list splits, retrieve rows in batches, identify parquet URLs):
  - /splits  -> list_splits()
  - /rows    -> list_rows()   (paginated via offset/length)
  - /parquet -> parquet_urls()

Auth: a gated dataset (Svarah is gated) requires an HF token with accepted access conditions. Token is passed in
explicitly (constructor arg or HF_TOKEN env var read by the caller) -- this module never reads the environment
itself and never assumes a token is valid or that access has been granted. Without an accepted-and-tokened
request, the real API returns 401/403 for a gated dataset; DatasetsServerError carries that status code so a
caller can distinguish "not authorized yet" from a real connection problem.

Per the current owner instruction, nothing in this file has been run against the real API in this session --
tests use unittest.mock to stub urllib so no network call to huggingface.co happens from this repo's test suite.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

BASE_URL = "https://datasets-server.huggingface.co"


class DatasetsServerError(Exception):
    def __init__(self, status: int, url: str, body: str = ""):
        self.status = status
        self.url = url
        self.body = body
        super().__init__(f"HTTP {status} from {url}" + (f": {body}" if body else ""))


@dataclass
class Client:
    token: str | None = None
    base_url: str = BASE_URL
    timeout: float = 15.0

    def _get(self, path: str, params: dict) -> dict:
        qs = "&".join(f"{k}={urllib.parse.quote(str(v))}" for k, v in params.items())
        url = f"{self.base_url}{path}?{qs}"
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise DatasetsServerError(e.code, url, e.read().decode(errors="replace")) from e

    def list_splits(self, dataset: str) -> list[dict]:
        """[{"dataset":..., "config":..., "split":...}, ...] -- one entry per config/split combination."""
        return self._get("/splits", {"dataset": dataset}).get("splits", [])

    def list_rows(self, dataset: str, config: str, split: str, offset: int = 0, length: int = 100) -> dict:
        """Raw /rows response: {"rows": [{"row_idx":..., "row": {...column values...}}, ...], "num_rows_total":...}.
        Paginate by calling again with offset += length until fewer than `length` rows come back."""
        return self._get("/rows", {"dataset": dataset, "config": config, "split": split,
                                    "offset": offset, "length": length})

    def iter_rows(self, dataset: str, config: str, split: str, page_size: int = 100):
        """Generator over every row, paginating list_rows() internally. Caller controls how many pages it consumes
        -- does not itself impose a dataset-size limit or retry policy."""
        offset = 0
        while True:
            page = self.list_rows(dataset, config, split, offset=offset, length=page_size)
            rows = page.get("rows", [])
            if not rows:
                return
            for entry in rows:
                yield entry
            offset += len(rows)
            if offset >= page.get("num_rows_total", offset):
                return

    def parquet_urls(self, dataset: str, config: str, split: str) -> list[str]:
        """Direct-download parquet file URLs (on the HF hub CDN) for this config/split, per requirement 1's
        "identify parquet download URLs." Does not download them -- that's a deliberate line this module doesn't
        cross without separate, explicit authorization."""
        data = self._get("/parquet", {"dataset": dataset})
        urls = []
        for f in data.get("parquet_files", []):
            if f.get("config") == config and f.get("split") == split:
                urls.append(f["url"])
        return urls
