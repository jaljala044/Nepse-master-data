import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import p196_ca_attribution
import p224_ca_unavailable_research


class CorporateAction196ResearchTests(unittest.TestCase):
    def test_verified_event_date_is_loaded(self):
        events = p196_ca_attribution.load_ca()
        self.assertEqual(set(events), {"LBBL", "DORDI", "BNHC"})
        self.assertEqual(sum(len(v) for v in events.values()), 3)
        self.assertEqual(events["LBBL"][0]["date"], "2025-01-05")
        self.assertEqual(events["DORDI"][0]["date"], "2025-02-27")
        self.assertEqual(events["BNHC"][0]["date"], "2026-02-16")

    def test_196_unavailable_rows_are_classified_without_promotion(self):
        rows, events, zeuton = p224_ca_unavailable_research.build_register()
        self.assertEqual(len(rows), 196)
        self.assertEqual(Counter(r["symbol"] for r in rows),
                         {"LBBL": 187, "BNHC": 6, "DORDI": 3})
        counts = Counter(r["candidate_match_status"] for r in rows)
        self.assertEqual(counts["SECONDARY_BOOK_CLOSE_PROXIMITY_ONLY"], 1)
        self.assertEqual(counts["NO_AVAILABLE_EVENT_WITHIN_10_DAYS"], 195)
        candidate = next(r for r in rows
                         if r["candidate_match_status"] == "SECONDARY_BOOK_CLOSE_PROXIMITY_ONLY")
        self.assertEqual((candidate["symbol"], candidate["date"]), ("LBBL", "2021-12-12"))
        self.assertEqual(candidate["attribution_decision"], "UNRESOLVED_NOT_ATTRIBUTED")
        self.assertEqual(candidate["price_adjustment_allowed"], "false")
        self.assertEqual(candidate["admitted_records"], "0")
        self.assertTrue(any(r.get("symbol") == "LBBL" for r in zeuton))
        self.assertEqual(len(events), 10)

    def test_ohlc_parser_uses_safe_literal_evaluation(self):
        parsed = p196_ca_attribution.parse_ohlc("(100, 110, 90, 105, 1000)")
        self.assertEqual(parsed[3], 105)
        self.assertIsNone(p196_ca_attribution.parse_ohlc(""))


if __name__ == "__main__":
    unittest.main()
