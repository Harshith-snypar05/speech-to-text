"""Tests for hf_datasets_client.py. All HTTP is mocked (unittest.mock) -- no network call to huggingface.co or
anywhere else happens when this file runs, per the current owner instruction not to access Svarah yet."""
import json
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

from hf_datasets_client import Client, DatasetsServerError


def _fake_response(payload: dict):
    m = MagicMock()
    m.read.return_value = json.dumps(payload).encode()
    m.__enter__.return_value = m
    m.__exit__.return_value = False
    return m


class TestClient(unittest.TestCase):
    @patch("hf_datasets_client.urllib.request.urlopen")
    def test_list_splits(self, mock_urlopen):
        mock_urlopen.return_value = _fake_response({"splits": [{"dataset": "x", "config": "default", "split": "test"}]})
        c = Client()
        splits = c.list_splits("ai4bharat/Svarah")
        self.assertEqual(splits, [{"dataset": "x", "config": "default", "split": "test"}])
        called_url = mock_urlopen.call_args[0][0].full_url
        self.assertIn("/splits", called_url)
        self.assertIn("ai4bharat", called_url)

    @patch("hf_datasets_client.urllib.request.urlopen")
    def test_token_sent_as_bearer_header(self, mock_urlopen):
        mock_urlopen.return_value = _fake_response({"splits": []})
        c = Client(token="secret-token")
        c.list_splits("ai4bharat/Svarah")
        sent_req = mock_urlopen.call_args[0][0]
        self.assertEqual(sent_req.get_header("Authorization"), "Bearer secret-token")

    @patch("hf_datasets_client.urllib.request.urlopen")
    def test_no_token_sends_no_auth_header(self, mock_urlopen):
        mock_urlopen.return_value = _fake_response({"splits": []})
        c = Client(token=None)
        c.list_splits("ai4bharat/Svarah")
        sent_req = mock_urlopen.call_args[0][0]
        self.assertIsNone(sent_req.get_header("Authorization"))

    @patch("hf_datasets_client.urllib.request.urlopen")
    def test_gated_dataset_without_access_raises_with_status(self, mock_urlopen):
        # the expected real-world failure mode for a gated dataset without an accepted, tokened request
        err = urllib.error.HTTPError("url", 401, "Unauthorized", {}, None)
        err.read = lambda: b'{"error":"access to this dataset is restricted"}'
        mock_urlopen.side_effect = err
        c = Client(token=None)
        with self.assertRaises(DatasetsServerError) as ctx:
            c.list_splits("ai4bharat/Svarah")
        self.assertEqual(ctx.exception.status, 401)

    @patch("hf_datasets_client.urllib.request.urlopen")
    def test_list_rows_passes_pagination_params(self, mock_urlopen):
        mock_urlopen.return_value = _fake_response({"rows": [], "num_rows_total": 6656})
        c = Client()
        c.list_rows("ai4bharat/Svarah", "default", "test", offset=100, length=50)
        url = mock_urlopen.call_args[0][0].full_url
        self.assertIn("offset=100", url)
        self.assertIn("length=50", url)

    @patch("hf_datasets_client.urllib.request.urlopen")
    def test_iter_rows_paginates_until_exhausted(self, mock_urlopen):
        # synthetic: 5 total rows, page_size=2 -> pages of 2,2,1 then stop
        pages = [
            {"rows": [{"row_idx": 0, "row": {}}, {"row_idx": 1, "row": {}}], "num_rows_total": 5},
            {"rows": [{"row_idx": 2, "row": {}}, {"row_idx": 3, "row": {}}], "num_rows_total": 5},
            {"rows": [{"row_idx": 4, "row": {}}], "num_rows_total": 5},
        ]
        mock_urlopen.side_effect = [_fake_response(p) for p in pages]
        c = Client()
        got = list(c.iter_rows("ai4bharat/Svarah", "default", "test", page_size=2))
        self.assertEqual([r["row_idx"] for r in got], [0, 1, 2, 3, 4])
        self.assertEqual(mock_urlopen.call_count, 3)

    @patch("hf_datasets_client.urllib.request.urlopen")
    def test_parquet_urls_filters_by_config_and_split(self, mock_urlopen):
        mock_urlopen.return_value = _fake_response({"parquet_files": [
            {"config": "default", "split": "test", "url": "https://hf.co/a.parquet"},
            {"config": "default", "split": "train", "url": "https://hf.co/b.parquet"},
        ]})
        c = Client()
        urls = c.parquet_urls("ai4bharat/Svarah", "default", "test")
        self.assertEqual(urls, ["https://hf.co/a.parquet"])


if __name__ == "__main__":
    unittest.main()
