"""Pin the round-10/11 floorsheet-residual adjudication evidence."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"


def _load(name):
    return json.loads((EV / name).read_text())


class VolumeOnlyAdjudicationTest(unittest.TestCase):
    def test_volumes_identical(self):
        d = _load("volume_only_residual_adjudication_2026-11-29.json")
        self.assertEqual(d["rows"], 11026)
        self.assertEqual(d["admitted_records"], 0)

    def test_large_tail_is_pref_share_dominated(self):
        d = _load("volume_only_large_tail_2026-11-29.json")
        self.assertEqual(d["count"], len(d["rows"]))
        p = sum(v for k, v in d["symbol_histogram"].items() if k.endswith("P"))
        self.assertGreater(p, d["count"] // 3)
        self.assertEqual(d["admitted_records"], 0)


class ClassifierReconciliationTest(unittest.TestCase):
    def test_cross_tab_conserved(self):
        d = _load("floorsheet_mismatch_classifier_reconciliation_2026-11-29.json")
        self.assertEqual(sum(d["cross_tab"].values()), 41549)
        self.assertEqual(d["genuine_conflict_keys"], 2386)
        self.assertEqual(d["admitted_records"], 0)


class GenuineAnomalyAdjudicationTest(unittest.TestCase):
    def test_in_window_verdicts(self):
        d = _load("genuine_anomaly_official_adjudication_2026-11-29.json")
        self.assertEqual(d["rows"], 43)
        self.assertEqual(sum(d["verdicts"].values()), 43)
        self.assertEqual(d["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()
