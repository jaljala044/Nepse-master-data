"""P321 regression tests — floorsheet broker intelligence."""
import csv
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tools"))
import p321_floorsheet_broker_intelligence as m  # noqa: E402

EV = ROOT / "evidence"
MANIFEST = EV / "p321_broker_export_manifest_2026-12-01.json"
EXC = EV / "p321_transaction_flagged_exceptions_2026-12-01.csv"
DAILY = EV / "p321_broker_daily_aggregates_2026-12-01.csv"
WINDOW = EV / "p321_broker_window_analytics_2026-12-01.csv"
DATES = EV / "p321_date_availability_2026-12-01.csv"


def row(**kw):
    base = {"#": "1", "Transact. No.": "201501012413322",
            "Symbol": "ADBL", "Buyer": "14", "Seller": "37",
            "Quantity": "31", "Rate": "479.0", "Amount": "14849.0",
            "Date": "2015-01-01"}
    base.update(kw)
    return base


class TestEligibility(unittest.TestCase):
    def test_clean_row_eligible(self):
        flags, ok, _ = m.eligibility(row(), "2015-01-01")
        self.assertTrue(ok)
        self.assertIn("AMOUNT_EXACT", flags)

    def test_bad_seller_syntax_ineligible(self):
        flags, ok, _ = m.eligibility(row(Seller="LBL"), "2015-01-01")
        self.assertFalse(ok)
        self.assertIn("SELLER_CODE_SYNTAX", flags)

    def test_subunit_rounding_flagged_not_rejected(self):
        # qty*rate=14849.4 vs amount=14849.0 -> 0.4 diff -> tolerance
        flags, ok, _ = m.eligibility(
            row(Quantity="31", Rate="479.0", Amount="14849.0",
                **{"Transact. No.": "X1"}), "2015-01-01")
        # craft exact: use qty=1 rate=100.4 amount=100.0 -> diff .4
        flags, ok, _ = m.eligibility(
            row(Quantity="1", Rate="100.4", Amount="100.0"), "2015-01-01")
        self.assertTrue(ok)
        self.assertIn("AMOUNT_ROUNDING_TOLERANCE_PENDING_POLICY", flags)

    def test_large_amount_mismatch_rejected(self):
        flags, ok, _ = m.eligibility(
            row(Quantity="10", Rate="100", Amount="999"), "2015-01-01")
        self.assertFalse(ok)
        self.assertIn("AMOUNT_MISMATCH", flags)

    def test_date_mismatch_rejected(self):
        flags, ok, _ = m.eligibility(row(), "2015-01-02")
        self.assertFalse(ok)
        self.assertIn("DATE_MISMATCH", flags)


class TestArtifacts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.man = json.loads(MANIFEST.read_text())
        cls.exc = list(csv.DictReader(EXC.open(newline="")))
        cls.daily = list(csv.DictReader(DAILY.open(newline="")))
        cls.win = list(csv.DictReader(WINDOW.open(newline="")))
        cls.dates = list(csv.DictReader(DATES.open(newline="")))

    def test_manifest_controls(self):
        self.assertEqual(self.man["admitted_records"], 0)
        self.assertFalse(self.man["production_activation"])
        self.assertFalse(self.man["backtest_eligibility"])
        self.assertFalse(self.man["training_eligibility"])

    def test_coverage_and_missing_dates(self):
        cov = self.man["coverage"]
        self.assertEqual(cov["dates_with_floorsheet"], 439)
        self.assertEqual(sorted(cov["fs_missing_dates"]), sorted(
            ["2015-06-01", "2016-02-21", "2016-04-05", "2016-08-08",
             "2016-08-09", "2016-08-10", "2016-11-30"]))
        self.assertEqual(cov["first_date"], "2015-01-01")
        self.assertEqual(cov["last_date"], "2016-12-29")

    def test_reconciliation_all_dates(self):
        v = self.man["validation"]
        self.assertEqual(v["dates_buy_sell_reconciled"], 438)
        self.assertEqual(v["dates_buy_sell_mismatch"], 0)
        self.assertEqual(v["duplicate_contract_rows"], 173)
        self.assertEqual(v["flag_counts"][
            "AMOUNT_ROUNDING_TOLERANCE_PENDING_POLICY"], 204)
        self.assertEqual(v["flag_counts"]["SELLER_CODE_SYNTAX"], 1480)

    def test_exceptions_file_only_flagged(self):
        self.assertLess(len(self.exc), 10000)
        for r in self.exc:
            self.assertEqual(r["admitted_records"], "0")
            fl = set(r["flags"].split("|")) - {"AMOUNT_EXACT"}
            self.assertTrue(fl or r["eligible"] == "false",
                            r["transact_no"])

    def test_daily_aggregates_net_consistency(self):
        # for every date, sum of broker net_qty must be ~0 (every txn has
        # exactly one buyer and one seller)
        nets = {}
        for r in self.daily:
            nets[r["trade_date"]] = nets.get(r["trade_date"],
                                             Decimal(0)) + Decimal(
                r["net_qty"])
        self.assertTrue(nets)
        for dt, n in nets.items():
            self.assertEqual(n, 0, dt)

    def test_window_rows_shape(self):
        self.assertEqual(len(self.win), 50)  # broker codes observed
        r = self.win[0]
        for w in m.WINDOWS:
            self.assertIn(f"{w}_net_turnover", r)
            self.assertIn(f"{w}_participation_pct", r)
        self.assertIn(r["streak_direction"],
                      ("ACCUMULATION", "DISTRIBUTION", "FLAT"))

    def test_date_availability_marks_missing(self):
        by_date = {r["trade_date"]: r for r in self.dates}
        for dt in self.man["coverage"]["fs_missing_dates"]:
            self.assertEqual(by_date[dt]["floorsheet_status"],
                             "MISSING_FLOORSHEET_ALL_SOURCES")
        self.assertEqual(by_date["2015-02-18"]["floorsheet_status"],
                         "PRESENT")
        self.assertIn("SESSION_NO_BARS",
                      by_date["2015-02-18"]["restriction"])

    def test_input_hashes_present(self):
        self.assertEqual(len(self.man["inputs"]["file_hashes_sha256"]),
                         439)
        for h in self.man["inputs"]["file_hashes_sha256"][:5]:
            self.assertEqual(len(h["sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
