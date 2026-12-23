"""P275 regression tests — lifecycle/CA/calendar recovery ledgers.

Validates schema and fail-closed invariants for the 2026-12-01 recovery
artifacts. These are review-only ledgers; nothing here admits records.
"""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVID = ROOT / "evidence"

LIFE_CSV = EVID / "p275_lifecycle_floorsheet_adjudication_2026-12-01.csv"
CA_CSV = EVID / "p275_ca_official_news_reconciliation_2026-12-01.csv"
CAL_CSV = EVID / "p275_ambiguous_calendar_reconciliation_2026-12-01.csv"
NLO_JSON = EVID / "p275_nlo_status_investigation_2026-12-01.json"

LIFE_SYMBOLS = "API BARUN GBBL GBLBS GILB GRDBL HIDCL HLBSL JSLBB MATRI MERO MNBBL NGPL NLO NMB NMBMF NMFBS PRIN PRVU RBCL RSDC SBL SHINE SWMF VLBS".split()
CA_VERDICTS = {"OFFICIAL_NEWS_CORROBORATED", "OFFICIAL_NEWS_NEARBY_REVIEW", "NO_OFFICIAL_NEWS_IN_FEED_WINDOW"}
CAL_STATUSES = {"verified_open", "verified_closed", "verified_exceptional_open", "verified_exceptional_closed", "project_accepted_open"}


class TestLifecycleLedger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(csv.DictReader(LIFE_CSV.read_text().splitlines()))

    def test_all_25_p275_symbols_present(self):
        self.assertEqual(sorted(r["symbol"] for r in self.rows), sorted(LIFE_SYMBOLS))

    def test_required_fields_nonempty(self):
        for r in self.rows:
            for f in ("symbol", "register_status", "floorsheet_csv_lineage_first", "proposed_disposition", "review_note", "evidence_paths"):
                self.assertTrue(r[f], f"{r['symbol']} missing {f}")

    def test_rbcl_promotion_preconditions(self):
        rbcl = next(r for r in self.rows if r["symbol"] == "RBCL")
        self.assertEqual(rbcl["floorsheet_csv_lineage_first"], "2015-06-22")
        self.assertIn("verified_secondary_first_trade_archive_match", rbcl["proposed_disposition"])
        # promotion must cite the 13.5-month clean-coverage argument
        self.assertIn("13.5 months", rbcl["review_note"])

    def test_unverified_register_rows_have_no_promotion(self):
        for r in self.rows:
            if r["register_status"] == "unverified" and r["symbol"] != "RBCL":
                self.assertNotIn("PROMOTION", r["proposed_disposition"], r["symbol"])


class TestCaLedger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(csv.DictReader(CA_CSV.read_text().splitlines()))

    def test_eighty_suspects(self):
        self.assertEqual(len(self.rows), 80)

    def test_verdict_vocabulary_and_fields(self):
        for r in self.rows:
            self.assertIn(r["verdict"], CA_VERDICTS)
            if r["verdict"] == "NO_OFFICIAL_NEWS_IN_FEED_WINDOW":
                self.assertEqual(r["news_published_date"], "")
            else:
                self.assertTrue(r["news_published_date"])
                self.assertTrue(r["news_headline"])
                self.assertIn("NEPSE", r["source"])

    def test_no_adjustment_factors_emitted(self):
        # ledger must never carry applied factors — evidence only
        for r in self.rows:
            for k in r:
                self.assertNotIn("factor", k.lower())
                self.assertNotIn("adjusted_price", k.lower())


class TestCalendarReconciliation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = list(csv.DictReader(CAL_CSV.read_text().splitlines()))

    def test_exactly_14_dates(self):
        self.assertEqual(len(self.rows), 14)

    def test_all_resolved_in_master_data(self):
        for r in self.rows:
            self.assertEqual(r["reconciliation"], "RESOLVED_IN_MASTER_DATA", r["date"])
            self.assertTrue(r["master_data_status"].startswith("verified"), r["date"])

    def test_20210307_flagged_as_correction(self):
        r = next(x for x in self.rows if x["date"] == "2021-03-07")
        self.assertEqual(r["master_data_status"], "verified_open")


class TestNloStatus(unittest.TestCase):
    def test_not_suspended_official_active(self):
        d = json.loads(NLO_JSON.read_text())
        self.assertEqual(d["finding"].split("—")[0].strip(), "NOT_SUSPENDED")
        self.assertEqual(d["admitted_records"], 0)
        # corporate actions must be documented, none invented
        self.assertGreaterEqual(len(d["corporate_actions_documented"]), 3)
        for ca in d["corporate_actions_documented"]:
            self.assertIn("type", ca)


if __name__ == "__main__":
    unittest.main()
