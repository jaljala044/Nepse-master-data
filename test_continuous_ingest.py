"""P319 continuous ingestion — fixture tests (no network)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import continuous_ingest as ci  # noqa: E402

CAL = {"2026-12-01": ("verified_open", ""),
       "2026-12-02": ("verified_open", ""),
       "2026-12-05": ("verified_closed", ""),
       "2026-12-06": ("verified_open", "")}


def row(sym, o=100, h=110, l=90, c=105, v=1000, t=105000):
    return {"symbol": sym, "open": o, "high": h, "low": l,
            "close": c, "volume": v, "turnover": t,
            "totalTransaction": 5, "previousClose": 99}


class TestNormalize(unittest.TestCase):
    def test_clean_rows_trade(self):
        rows, fl = ci.normalize_records("x", [row("AAA")], "2026-12-01")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["trading_status"], "TRADED")
        self.assertEqual(rows[0]["symbol"], "AAA")

    def test_invalid_geometry_quarantined(self):
        bad = row("BBB", o=200, h=110, l=90, c=105)
        rows, fl = ci.normalize_records("x", [bad], "2026-12-01")
        self.assertIn("INVALID_GEOMETRY", rows[0]["flags"])
        self.assertEqual(rows[0]["trading_status"], "QUARANTINED")
        self.assertEqual(fl["INVALID_GEOMETRY"], 1)

    def test_identical_adjacent_is_review_not_reject(self):
        prev = {"CCC": (100.0, 110.0, 90.0, 105.0)}
        rows, fl = ci.normalize_records("x", [row("CCC")],
                                        "2026-12-01", prev_bars=prev)
        self.assertIn("REVIEW_IDENTICAL_ADJACENT", rows[0]["flags"])
        self.assertEqual(rows[0]["trading_status"], "TRADED")
        self.assertEqual(fl["REVIEW_IDENTICAL_ADJACENT"], 1)

    def test_duplicate_key_rejected(self):
        rows, fl = ci.normalize_records(
            "x", [row("DDD"), row("DDD", c=106)], "2026-12-01")
        self.assertEqual(len(rows), 1)
        self.assertEqual(fl["DUPLICATE_KEY"], 1)

    def test_nonintegral_volume_flagged(self):
        r = row("EEE", v=1000.5)
        rows, _ = ci.normalize_records("x", [r], "2026-12-01")
        self.assertIn("NONINTEGRAL_VOLUME", rows[0]["flags"])

    def test_missing_symbol_skipped(self):
        rows, _ = ci.normalize_records("x", [{"open": 1}], "d")
        self.assertEqual(rows, [])


class TestCalendar(unittest.TestCase):
    def test_open_sessions_between_exclusive_start(self):
        got = ci.open_sessions_between(CAL, "2026-12-01", "2026-12-06")
        self.assertEqual(got, ["2026-12-02", "2026-12-06"])

    def test_session_status(self):
        self.assertEqual(ci.session_status(CAL, "2026-12-05"),
                         "verified_closed")
        self.assertEqual(ci.session_status(CAL, "1999-01-01"),
                         "NOT_IN_CALENDAR")


class TestSessionClassify(unittest.TestCase):
    def test_confirmed_trading(self):
        ps = {"a": {"status": "OK", "rows": 5}}
        self.assertEqual(ci.classify_session("d", "verified_open", ps),
                         "CONFIRMED_TRADING")

    def test_provider_outage(self):
        ps = {"a": {"status": "PROVIDER_OUTAGE", "rows": 0}}
        self.assertEqual(ci.classify_session("d", "verified_open", ps),
                         "PROVIDER_OUTAGE")

    def test_non_trading(self):
        self.assertEqual(ci.classify_session("d", "verified_closed", {}),
                         "CONFIRMED_NON_TRADING")

    def test_missing_evidence(self):
        self.assertEqual(ci.classify_session("d", "verified_open", {}),
                         "MISSING_EVIDENCE")


class TestStoreRaw(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = ci.STG
        ci.STG = Path(self.tmp.name)
        ci.RAW = ci.STG / "raw"
        ci.CAND = ci.STG / "candidates"

    def tearDown(self):
        ci.STG = self._old
        ci.RAW = ci.STG / "raw"
        ci.CAND = ci.STG / "candidates"
        self.tmp.cleanup()

    def test_idempotent_and_revision(self):
        p, d1, n1, skip1 = ci.store_raw("s", "2026-12-01",
                                      {"a": 1}, {})
        p2, d2, n2, skip2 = ci.store_raw("s", "2026-12-01",
                                       {"a": 1}, {})
        self.assertTrue(skip2)
        self.assertEqual(d1, d2)
        # changed payload -> revision preserved, original kept
        p3, d3, n3, skip3 = ci.store_raw("s", "2026-12-01",
                                       {"a": 2}, {})
        self.assertFalse(skip3)
        self.assertTrue(p3.name.endswith(".r1.json"))
        self.assertTrue(p.exists())


class TestCheckpoint(unittest.TestCase):
    def test_advance_monotonic(self):
        cp = {"sources": {}}
        ci.advance_checkpoint(cp, "s", "2026-12-02")
        ci.advance_checkpoint(cp, "s", "2026-12-01")
        self.assertEqual(cp["sources"]["s"]["last_completed_date"],
                         "2026-12-02")


class TestReconcile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._old = (ci.STG, ci.RAW, ci.CAND)
        ci.STG = Path(self.tmp.name)
        ci.RAW = ci.STG / "raw"
        ci.CAND = ci.STG / "candidates"

    def tearDown(self):
        ci.STG, ci.RAW, ci.CAND = self._old
        self.tmp.cleanup()

    def test_agreement_and_conflict(self):
        day = "2026-12-01"
        (ci.RAW / "nepse_official_today_price").mkdir(parents=True)
        (ci.RAW / "nepse_official_today_price" / f"{day}.json"
         ).write_text(json.dumps({"records": [row("AAA")]}))
        res = ci.reconcile_day(day, cal=CAL)
        self.assertEqual(res["admitted_records"], 0)
        self.assertIn("pairs_compared", res)


if __name__ == "__main__":
    unittest.main()
