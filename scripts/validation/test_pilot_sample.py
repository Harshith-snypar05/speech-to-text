"""Tests for pilot_sample.py. Synthetic manifest entries only."""
import unittest

from pilot_sample import select_pilot


def _fake_entries(l1_counts: dict[str, int]) -> list[dict]:
    entries = []
    for l1, count in l1_counts.items():
        for i in range(count):
            entries.append({"id": f"{l1}_{i}", "l1": l1})
    return entries


class TestSelectPilot(unittest.TestCase):
    def test_returns_exactly_n_when_enough_available(self):
        entries = _fake_entries({"hindi": 30, "tamil": 30, "kannada": 30})
        picked = select_pilot(entries, n=50, seed=0)
        self.assertEqual(len(picked), 50)

    def test_returns_fewer_when_not_enough_available(self):
        entries = _fake_entries({"hindi": 5, "tamil": 3})
        picked = select_pilot(entries, n=50, seed=0)
        self.assertEqual(len(picked), 8)

    def test_no_single_l1_dominates_a_small_sample(self):
        # one L1 has far more rows than the others -- round-robin must still give every L1 a fair share
        entries = _fake_entries({"hindi": 1000, "tamil": 5, "kannada": 5})
        picked = select_pilot(entries, n=12, seed=0)
        counts = {}
        for e in picked:
            counts[e["l1"]] = counts.get(e["l1"], 0) + 1
        self.assertEqual(counts.get("tamil"), 4)
        self.assertEqual(counts.get("kannada"), 4)
        self.assertEqual(counts.get("hindi"), 4)

    def test_deterministic_given_same_seed(self):
        entries = _fake_entries({"hindi": 20, "tamil": 20})
        p1 = select_pilot(entries, n=10, seed=0)
        p2 = select_pilot(entries, n=10, seed=0)
        self.assertEqual([e["id"] for e in p1], [e["id"] for e in p2])

    def test_different_seeds_can_give_different_picks(self):
        entries = _fake_entries({"hindi": 20, "tamil": 20})
        p1 = select_pilot(entries, n=10, seed=0)
        p2 = select_pilot(entries, n=10, seed=1)
        self.assertNotEqual([e["id"] for e in p1], [e["id"] for e in p2])

    def test_no_duplicates_in_selection(self):
        entries = _fake_entries({"hindi": 15, "tamil": 15, "kannada": 15})
        picked = select_pilot(entries, n=40, seed=0)
        ids = [e["id"] for e in picked]
        self.assertEqual(len(ids), len(set(ids)))


if __name__ == "__main__":
    unittest.main()
