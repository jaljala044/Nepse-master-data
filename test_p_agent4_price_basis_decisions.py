import csv
import json
import tempfile
import unittest
from pathlib import Path

from tools.p_agent4_price_basis_decisions import (
    bs_label_window, load_ca_events, load_verified, main)

ROOT = Path(__file__).resolve().parent


class BsWindowTest(unittest.TestCase):
    def test_window_maps_bs_to_gregorian(self):
        w = bs_label_window("2071/2072")
        self.assertEqual(w, ("2014-04-01", "2015-08-31"))

    def test_single_year_label(self):
        self.assertEqual(bs_label_window("2073"), ("2016-04-01", "2016-08-31"))

    def test_bad_label_returns_none(self):
        self.assertIsNone(bs_label_window(""))
        self.assertIsNone(bs_label_window("abc"))


class DecisionArtifactTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vmap = load_verified()
        cls.ca = load_ca_events()

    def test_all_candidate_bars_are_raw(self):
        # every verified 2015/2016 bar feeding decisions is unadjusted
        self.assertTrue(self.vmap)
        self.assertTrue(all(v.get("price_basis") == "raw"
                            for v in self.vmap.values()))

    def test_ca_events_loaded_with_windows(self):
        self.assertTrue(self.ca)
        zeuton = [e for e in self.ca if e["source"] == "zeuton"]
        self.assertTrue(any(e["window"] for e in zeuton))

    def test_decision_artifact_covers_291(self):
        j = ROOT / "evidence" / "p_agent4_price_basis_decisions_2026-12-02.json"
        self.assertTrue(j.exists(), "run tools/p_agent4_price_basis_decisions.py")
        d = json.loads(j.read_text())
        self.assertEqual(d["summary"]["input_rows"], 291)
        self.assertEqual(len(d["decisions"]), 291)
        self.assertEqual(d["summary"]["admitted_records"], 0)
        fields = {x["field"] for x in d["decisions"]}
        self.assertEqual(fields, {"close", "turnover"})
        for x in d["decisions"]:
            self.assertTrue(x["decision"].startswith("PRICE_BASIS_"))
            self.assertIn("agent4_price_basis", x["note"])

    def test_decisions_csv_row_count(self):
        p = ROOT / "evidence" / "p_agent4_price_basis_decisions_2026-12-02.csv"
        rows = list(csv.DictReader(open(p, encoding="utf-8-sig")))
        self.assertEqual(len(rows), 291)
        self.assertEqual({r["field"] for r in rows}, {"close", "turnover"})


if __name__ == "__main__":
    unittest.main()
