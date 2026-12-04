"""P333-P340 broker history recovery regressions."""
import csv
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "tools"))
import p333_p340_broker_history_recovery as r  # noqa: E402


class TestInventory(unittest.TestCase):
    def test_inventory_covers_affected(self):
        fp = r.INV
        if not fp.is_file():
            self.skipTest("inventory not run")
        rows = list(csv.DictReader(fp.open(newline="")))
        self.assertGreaterEqual(len(rows), 670)
        self.assertTrue(all(x["admitted_records"] == "0"
                            for x in rows))
        self.assertTrue(any(x["missing_vs_max"] not in ("", "0")
                            for x in rows))

    def test_recovery_population_positive(self):
        fp = r.INV_SUM
        if not fp.is_file():
            self.skipTest("summary not run")
        d = json.loads(fp.read_text())
        self.assertGreater(d["recovery_population_txn_rows"], 0)
        self.assertEqual(d["admitted_records"], 0)


class TestClassification(unittest.TestCase):
    def test_classification_vocab(self):
        fp = r.CLS
        if not fp.is_file():
            self.skipTest("p334 not run")
        rows = list(csv.DictReader(fp.open(newline="")))
        allowed = {"VERIFIED_COMPLETE", "RECOVERABLE", "PARTIAL",
                   "CONFLICT", "SINGLE_SOURCE_UNVERIFIABLE",
                   "BLOCKED_EXTERNAL"}
        self.assertTrue(all(x["classification"] in allowed
                            for x in rows))
        summ = json.loads(r.CLS_SUM.read_text())
        self.assertEqual(summ["admitted_records"], 0)


class TestP336Exactness(unittest.TestCase):
    def test_decimal_categories(self):
        fp = r.P336_SUM
        if not fp.is_file():
            self.skipTest("p336 not run")
        d = json.loads(fp.read_text())
        cats = set(d["categories"])
        self.assertTrue(cats <= {"EXACT_AGREE", "TOLERANCE_ONLY",
                                 "DIFF", "UNAVAILABLE"})
        self.assertTrue(d["sidecar_sha256_verified"])
        self.assertEqual(d["admitted_records"], 0)


class TestP335Checkpoint(unittest.TestCase):
    def test_checkpoint_hash_bound(self):
        fp = r.REB_CKPT
        if not fp.is_file():
            self.skipTest("p335 not run")
        d = json.loads(fp.read_text())
        self.assertIn("input_sha256", d)
        self.assertIn("done_dates", d)
        for sha in list(d["input_sha256"].values())[:3]:
            self.assertEqual(len(sha), 64)


class TestP337Report(unittest.TestCase):
    def test_windows_reported(self):
        fp = r.P337
        if not fp.is_file():
            self.skipTest("p337 not run")
        d = json.loads(fp.read_text())
        self.assertEqual(set(d["windows"]),
                         {"1D", "1W", "1M", "3M", "6M", "1Y", "2Y"})
        self.assertEqual(d["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()
