#!/usr/bin/env python3
"""Regression tests for T02/T03/T04/T05 calendar+identity artifacts.

Validates artifact structure, denominators and evidence bindings so a
silent corruption or denominator drift is caught.
"""
import csv
import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EVID = ROOT / "evidence"
CAL = ROOT / "calendar" / "trading_calendar.csv"


def load(name):
    return json.loads((EVID / name).read_text())


class TestCalendarCompletion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = load("t02_calendar_completion_2026-12-06.json")

    def test_post_anchor_sessions_present(self):
        days = [s["date"] for s in self.d["post_anchor_sessions"]]
        self.assertEqual(days, ["2026-12-04", "2026-12-05",
                                "2026-12-06"])

    def test_1204_certified_with_bs_date(self):
        s = self.d["post_anchor_sessions"][0]
        self.assertEqual(s["certification_status"], "CERTIFIED")
        self.assertEqual(s["exchange_status"], "OPEN")
        self.assertEqual(s["bikram_sambat"], "2083-08-18")
        self.assertTrue(s["exceptional_conditions"])

    def test_1205_non_session_not_missing(self):
        s = self.d["post_anchor_sessions"][1]
        self.assertEqual(s["exchange_status"], "NON_SESSION_WEEKDAY")
        self.assertEqual(s["disposition"],
                         "NON_SESSION_WEEKDAY_NO_DATA_EXPECTED")

    def test_1206_pending_not_missing(self):
        s = self.d["post_anchor_sessions"][2]
        self.assertEqual(s["certification_status"], "UNCERTIFIED")
        self.assertEqual(s["disposition"],
                         "PENDING_PUBLICATION_RETRY")

    def test_historical_denominators_preserved(self):
        den = self.d["historical_uncertified_sessions"]["denominators"]
        self.assertEqual(den["absent_sun_thu_2026"], 30)
        self.assertEqual(den["trading_evidenced_calendar_defects"], 12)
        self.assertEqual(den["unresolved_session_evidence"], 17)
        self.assertEqual(den["missing_evidence"], 1)
        self.assertEqual(
            len(self.d["historical_uncertified_sessions"]["dates"]),
            30)

    def test_calendar_row_hash_matches(self):
        # calendar artifact hash must match the file on disk
        actual = hashlib.sha256(CAL.read_bytes()).hexdigest()
        self.assertEqual(self.d["calendar_sha256_after"], actual)

    def test_calendar_csv_has_1204_open(self):
        with open(CAL, newline="", encoding="utf-8-sig") as f:
            rows = {r["date"]: r for r in csv.DictReader(f)}
        self.assertEqual(rows["2026-12-04"]["status"],
                         "verified_open")
        self.assertEqual(
            rows["2026-12-04"]["raw_evidence_sha256"],
            "7d263540d7eb2d4a121f49b2af710e0134094065a7f0c1361ef815"
            "983969ed46")


class TestVoidAdjudication(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = load("t03_market_wide_void_adjudication_2026-12-06.json")

    def test_denominators(self):
        den = self.d["denominators"]
        self.assertEqual(den["void_candidates"], 9)
        self.assertEqual(den["thin_sessions"], 3)
        self.assertEqual(den["total_dates"], 12)
        self.assertEqual(den["trading_confirmed"], 12)
        self.assertEqual(den["unresolved"], 0)

    def test_all_dates_have_evidence_binding(self):
        for r in self.d["dates"]:
            self.assertIn("calendar", r)
            self.assertEqual(r["calendar"]["status"], "verified_open")
            self.assertTrue(r["available_source_evidence"])
            self.assertTrue(r["missing_datasets"])
            self.assertTrue(r["remaining_restrictions"])

    def test_2018_11_11_weakest_date_flagged(self):
        r = [x for x in self.d["dates"] if x["date"] == "2018-11-11"][0]
        self.assertIn("INDEX_ONLY", r["trading_status"])
        self.assertIsNone(
            r["available_source_evidence"]["p296_chronology"])
        self.assertTrue(any("phantom" in x for x in
                            r["remaining_restrictions"]))

    def test_no_date_classified_holiday(self):
        for r in self.d["dates"]:
            self.assertNotIn("holiday", r["trading_status"].lower())
            self.assertNotEqual(r["calendar"]["status"],
                                "verified_closed")


class TestIdentityAddendum(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = load("t04_identity_reconciliation_2026-12-06.json")

    def test_merger_bindings_declared_unattested(self):
        preds = {b["predecessor"]: b
                 for b in self.d["merger_predecessor_bindings"]}
        self.assertEqual(set(preds), {"SDLBSL", "KLBSL", "NLBBL"})
        self.assertEqual(preds["SDLBSL"]["successor_candidate"],
                         "SMPDA")
        self.assertEqual(preds["KLBSL"]["successor_candidate"],
                         "MATRI")
        self.assertEqual(preds["NLBBL"]["successor_candidate"],
                         "NMLBBL")
        for b in preds.values():
            self.assertIn("UNATTESTED", b["status"])

    def test_promoter_companions_preserved_unresolved(self):
        for s in ("KLBSLP", "NLBBLP", "SDLBSLP"):
            self.assertEqual(
                self.d["promoter_share_companions"][s]["status"],
                "UNRESOLVED_IDENTITY_NOT_IN_AUTHORITATIVE_UNIVERSE")


class TestLifecycleRegister(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = json.loads(
            (EVID / "t05_lifecycle_register_2026-12-06.json")
            .read_text())

    def test_register_covers_master(self):
        self.assertEqual(self.d["artifact"]["securities"], 942)
        self.assertEqual(len(self.d["register"]), 942)

    def test_every_event_has_source_and_available_at(self):
        for sec in self.d["register"]:
            for e in sec["events"]:
                self.assertTrue(e.get("source"))
                self.assertTrue(e.get("available_at"))

    def test_no_fabricated_delist_dates(self):
        for sec in self.d["register"]:
            for e in sec["events"]:
                if e["event"] == "DELISTING":
                    self.assertIsNone(e["value"])
                    self.assertEqual(e["status"],
                                     "DELISTED_AS_OF_SNAPSHOT")

    def test_resumption_zero(self):
        self.assertEqual(
            self.d["artifact"]["event_counts"]["RESUMPTION"], 0)


if __name__ == "__main__":
    unittest.main()
